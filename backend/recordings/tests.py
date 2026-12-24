from unittest import mock

from botocore.exceptions import ClientError, EndpointConnectionError
from django.test import override_settings
from rest_framework.test import APITestCase

from accounts.models import User
from core import integrations
from core.models import AuditLog
from leads.models import Activity, Lead
from recordings.models import CallLog, Recording


def mk(email, role="agent"):
    return User.objects.create_user(email=email, password="x" * 14, name=email.split("@")[0], role=role)


def s3_error(code):
    return ClientError({"Error": {"Code": code, "Message": "m"}, "ResponseMetadata": {"HTTPStatusCode": 403}}, "HeadObject")


INIT = "/api/recordings/init/"
PRESIGNED = {"url": "https://b.s3.amazonaws.com/", "fields": {"key": "k"}}


@override_settings(S3_BUCKET="b", RECORDING_MAX_BYTES=1000)
class RecordingRetryTests(APITestCase):
    """A phone retries on its own, so every step must be safe to repeat and must say what went wrong."""

    def setUp(self):
        self.a1, self.a2 = mk("a1@x.com"), mk("a2@x.com")
        self.lead = Lead.objects.create(phone="+919000000001", assigned_to=self.a1)
        self.client.force_authenticate(self.a1)
        self.rid = "6f1c0d5e-3b1a-4a52-9d0f-2f7f3d2c9a11"

    def init(self, **extra):
        body = {"lead": self.lead.id, "content_type": "audio/mp4", "id": self.rid, **extra}
        with mock.patch("recordings.views.storage.presign_upload", return_value=PRESIGNED) as p:
            return self.client.post(INIT, body, format="json"), p

    def test_retrying_with_the_same_id_reuses_one_row_and_key(self):
        first, _ = self.init()
        again, presign = self.init()
        self.assertEqual((first.status_code, again.status_code), (201, 200))
        self.assertEqual(Recording.objects.count(), 1)
        self.assertEqual(presign.call_args.args[0], Recording.objects.get().s3_key)

    def test_an_id_is_optional_for_older_app_versions(self):
        with mock.patch("recordings.views.storage.presign_upload", return_value=PRESIGNED):
            r = self.client.post(INIT, {"lead": self.lead.id, "content_type": "audio/mp4"}, format="json")
        self.assertEqual(r.status_code, 201)

    def test_a_finished_upload_is_reported_not_repeated(self):
        self.init()
        Recording.objects.update(status="uploaded")
        r, presign = self.init()
        self.assertEqual(r.json(), {"id": self.rid, "uploaded": True})
        presign.assert_not_called()

    def test_ids_belonging_to_someone_else_or_garbage_are_refused(self):
        self.init()
        theirs = Lead.objects.create(phone="+919000000002", assigned_to=self.a2)
        self.client.force_authenticate(self.a2)
        with mock.patch("recordings.views.storage.presign_upload", return_value=PRESIGNED):
            r = self.client.post(INIT, {"lead": theirs.id, "content_type": "audio/mp4", "id": self.rid}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(self.init(id="not-a-uuid")[0].status_code, 400)

    @override_settings(S3_BUCKET="")
    def test_storage_not_connected_is_a_clear_503_and_leaves_no_stray_row(self):
        r = self.client.post(INIT, {"lead": self.lead.id, "content_type": "audio/mp4", "id": self.rid}, format="json")
        self.assertEqual(r.status_code, 503)
        self.assertIn("Amazon S3", r.json()["detail"])
        self.assertEqual(Recording.objects.count(), 0)

    def test_a_refused_presign_is_a_502_with_the_reason_and_no_stray_row(self):
        with mock.patch("recordings.views.storage.presign_upload", side_effect=s3_error("AccessDenied")):
            r = self.client.post(INIT, {"lead": self.lead.id, "content_type": "audio/mp4"}, format="json")
        self.assertEqual(r.status_code, 502)
        self.assertIn("IAM", r.json()["detail"])
        self.assertEqual(Recording.objects.count(), 0)

    def test_complete_says_what_went_wrong_and_is_safe_to_repeat(self):
        self.init()
        url = f"/api/recordings/{self.rid}/complete/"
        with mock.patch("recordings.views.storage.head", side_effect=s3_error("404")):
            self.assertEqual(self.client.post(url).status_code, 409)  # the phone uploads again
        with mock.patch("recordings.views.storage.head", side_effect=s3_error("403")):
            r = self.client.post(url)
        self.assertEqual(r.status_code, 502)
        self.assertIn("s3:GetObject", r.json()["detail"])
        with mock.patch("recordings.views.storage.head", side_effect=EndpointConnectionError(endpoint_url="https://x")):
            self.assertEqual(self.client.post(url).status_code, 502)
        self.assertEqual(Recording.objects.get().status, "pending")
        with mock.patch("recordings.views.storage.head", return_value={"ContentLength": 500, "ETag": '"e"'}):
            self.assertEqual(self.client.post(url).status_code, 200)
            self.assertEqual(self.client.post(url).status_code, 200)  # finishing twice changes nothing
        self.assertEqual(Recording.objects.get().status, "uploaded")
        self.assertEqual(Activity.objects.filter(lead=self.lead, kind="call").count(), 1)

    def test_complete_on_a_garbage_id_is_a_404_not_a_crash(self):
        self.assertEqual(self.client.post("/api/recordings/xyz/complete/").status_code, 404)

    def test_health_tells_the_call_library_whether_storage_is_connected(self):
        self.assertTrue(self.client.get("/api/recordings/health/").json()["storage_ready"])
        with override_settings(S3_BUCKET=""):
            self.assertFalse(self.client.get("/api/recordings/health/").json()["storage_ready"])


@override_settings(S3_BUCKET="b")
class StorageTestButtonTests(APITestCase):
    """Integrations > Amazon S3 > Test connection must prove recordings will really be saved."""

    UP_OK = mock.Mock(status_code=204, text="")
    GOT = mock.Mock(status_code=200, content=b"cs-leads connection test", text="")

    def run_check(self, post=UP_OK, head=None, got=GOT):
        head = head if head is not None else {"ContentLength": 24}
        with mock.patch("recordings.storage.s3"), \
             mock.patch("recordings.storage.presign_upload", return_value=PRESIGNED), \
             mock.patch("core.integrations.requests.post", return_value=post), \
             mock.patch("recordings.storage.head", **({"side_effect": head} if isinstance(head, Exception) else {"return_value": head})), \
             mock.patch("recordings.storage.presign_download", return_value="https://b.s3.amazonaws.com/x"), \
             mock.patch("core.integrations.requests.get", return_value=got):
            return integrations._t_s3()

    def test_passes_when_upload_check_and_playback_all_work(self):
        self.assertIn("Storage works", self.run_check())

    def test_names_the_fix_when_the_upload_is_refused(self):
        refused = mock.Mock(status_code=403, text="<Error><Code>AccessDenied</Code><Message>Access Denied</Message></Error>")
        with self.assertRaises(ValueError) as e:
            self.run_check(post=refused)
        self.assertIn("refused the test upload", str(e.exception))
        self.assertIn("s3:PutObject", str(e.exception))

    def test_shows_the_storage_message_for_codes_it_does_not_know(self):
        odd = mock.Mock(status_code=501, text="<Error><Code>NotAThing</Code><Message>Something odd happened</Message></Error>")
        with self.assertRaises(ValueError) as e:
            self.run_check(post=odd)
        self.assertIn("Something odd happened", str(e.exception))

    def test_catches_keys_that_can_write_but_not_read(self):
        with self.assertRaises(ValueError) as e:
            self.run_check(head=s3_error("403"))
        self.assertIn("cannot read it back", str(e.exception))

    @override_settings(S3_BUCKET="")
    def test_needs_a_bucket_first(self):
        with self.assertRaisesMessage(ValueError, "Enter the bucket name first."):
            integrations._t_s3()

    def test_the_admin_button_reports_ok_and_failure(self):
        self.client.force_authenticate(mk("boss@x.com", role="admin"))
        with mock.patch("core.integrations._t_s3", return_value="fine"):
            self.assertEqual(self.client.post("/api/admin/integrations/test/", {"group": "s3"}, format="json").json(), {"ok": True, "message": "fine"})
        with mock.patch("core.integrations._t_s3", side_effect=ValueError("nope")):
            self.assertEqual(self.client.post("/api/admin/integrations/test/", {"group": "s3"}, format="json").json(), {"ok": False, "message": "nope"})


@override_settings(EXOTEL_SID="s", EXOTEL_API_KEY="k", EXOTEL_API_TOKEN="t", EXOTEL_CALLER_ID="0800", TELEPHONY_WEBHOOK_SECRET="sec", PUBLIC_API_URL="https://x")
class CallsOnlyFromTheAppTests(APITestCase):
    def setUp(self):
        self.a1 = mk("a1@x.com")
        self.a1.phone = "9000000099"
        self.a1.save()
        self.lead = Lead.objects.create(phone="+919000000001", assigned_to=self.a1)
        self.client.force_authenticate(self.a1)

    def test_the_website_cannot_start_a_call(self):
        r = self.client.post(f"/api/leads/{self.lead.id}/call/")
        self.assertEqual(r.status_code, 403)
        self.assertIn("Android app", r.json()["detail"])
        self.assertEqual(CallLog.objects.count(), 0)

    def test_the_app_can(self):
        with mock.patch("recordings.telephony.requests.post") as p:
            p.return_value.json.return_value = {"Call": {"Sid": "CA9"}}
            r = self.client.post(f"/api/leads/{self.lead.id}/call/", headers={"X-Client": "app"})
        self.assertEqual(r.status_code, 202)
        self.assertEqual(CallLog.objects.count(), 1)


class SimDialTests(APITestCase):
    """The app shows agents a masked number, so the dialer has to get the real one from /dial/."""

    APP = {"HTTP_X_CLIENT": "app"}

    def setUp(self):
        self.a1, self.a2, self.mgr = mk("a1@x.com"), mk("a2@x.com"), mk("m@x.com", "manager")
        self.lead = Lead.objects.create(phone="+919876543210", assigned_to=self.a1)
        self.url = f"/api/leads/{self.lead.id}/dial/"

    def dial(self, user, **headers):
        self.client.force_authenticate(user)
        return self.client.post(self.url, **headers)

    def test_agent_dials_the_full_number_while_the_lead_stays_masked(self):
        r = self.dial(self.a1, **self.APP)
        self.assertEqual((r.status_code, r.json()), (200, {"phone": "+919876543210"}))
        self.assertNotIn("9876543210", self.client.get(f"/api/leads/{self.lead.id}/").content.decode())
        log = AuditLog.objects.get(action="call.sim_dialed")
        self.assertEqual((log.user, log.object_id), (self.a1, str(self.lead.id)))

    def test_manager_can_dial_any_lead(self):
        self.assertEqual(self.dial(self.mgr, **self.APP).json()["phone"], "+919876543210")

    def test_other_agents_and_pool_leads_are_refused(self):
        self.assertEqual(self.dial(self.a2, **self.APP).status_code, 404)
        Lead.objects.update(assigned_to=None)
        self.assertEqual(self.dial(self.a1, **self.APP).status_code, 404)
        self.assertFalse(AuditLog.objects.filter(action="call.sim_dialed").exists())

    def test_the_website_and_roles_without_sim_calls_are_refused(self):
        self.assertEqual(self.dial(self.a1).status_code, 403)
        with mock.patch.object(User, "can", return_value=False):
            self.assertEqual(self.dial(self.a1, **self.APP).status_code, 403)
        self.client.force_authenticate(None)
        self.assertEqual(self.client.post(self.url, **self.APP).status_code, 401)
