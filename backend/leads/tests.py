import hashlib
import hmac
import json
from unittest import mock

from django.test import override_settings
from rest_framework.test import APITestCase

from accounts.models import User
from leads.models import Lead, LeadSource, normalize_phone
from recordings.models import Recording


def mk(email, role="agent"):
    return User.objects.create_user(email=email, password="x" * 14, name=email.split("@")[0], role=role)


class PhoneTests(APITestCase):
    def test_normalize(self):
        self.assertEqual(normalize_phone("098765 43210"), "+919876543210")
        self.assertEqual(normalize_phone("+91 98765-43210"), "+919876543210")
        self.assertEqual(normalize_phone(""), "")


class IntakeTests(APITestCase):
    def setUp(self):
        self.a1, self.a2 = mk("a1@x.com"), mk("a2@x.com")
        self.src = LeadSource.objects.create(name="LP", kind="website")
        from automation.models import AutomationSettings
        cfg = AutomationSettings.get()
        cfg.assignment_mode = "auto"
        cfg.save()

    def post_site(self, phone, token=None):
        return self.client.post("/webhooks/website/", {"name": "Ravi", "phone": phone},
                                format="json", headers={"X-Source-Token": token or self.src.token})

    def test_website_requires_token(self):
        self.assertEqual(self.post_site("9876543210", token="wrong").status_code, 403)
        self.assertEqual(Lead.objects.count(), 0)

    def test_round_robin_balances_and_dedupes(self):
        self.post_site("9876543210")
        self.post_site("9876543211")
        self.assertEqual(sorted(Lead.objects.values_list("assigned_to", flat=True)), sorted([self.a1.id, self.a2.id]))
        self.post_site("+91 98765 43210")  # repeat enquiry
        self.assertEqual(Lead.objects.count(), 2)

    @override_settings(META_APP_SECRET="s3cret")
    def test_meta_rejects_bad_signature(self):
        body = json.dumps({"entry": []}).encode()
        r = self.client.post("/webhooks/meta/", body, content_type="application/json",
                             headers={"X-Hub-Signature-256": "sha256=bad"})
        self.assertEqual(r.status_code, 403)

    @override_settings(META_APP_SECRET="s3cret")
    def test_meta_valid_signature_creates_lead(self):
        body = json.dumps({"entry": [{"changes": [{"field": "leadgen", "value": {"leadgen_id": "123"}}]}]}).encode()
        sig = "sha256=" + hmac.new(b"s3cret", body, hashlib.sha256).hexdigest()
        graph = mock.Mock(**{"json.return_value": {"field_data": [
            {"name": "full_name", "values": ["Asha"]}, {"name": "phone_number", "values": ["+919000000001"]}]}})
        with mock.patch("leads.webhooks.requests.get", return_value=graph):
            r = self.client.post("/webhooks/meta/", body, content_type="application/json",
                                 headers={"X-Hub-Signature-256": sig})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(Lead.objects.get().name, "Asha")

    @override_settings(GOOGLE_ADS_WEBHOOK_KEY="gk")
    def test_google(self):
        bad = self.client.post("/webhooks/google/", {"google_key": "nope"}, format="json")
        self.assertEqual(bad.status_code, 403)
        ok = self.client.post("/webhooks/google/", {"google_key": "gk", "lead_id": "L1", "user_column_data": [
            {"column_id": "FULL_NAME", "string_value": "Meena"}, {"column_id": "PHONE_NUMBER", "string_value": "9111111111"}]},
            format="json")
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(Lead.objects.get().name, "Meena")


class AccessTests(APITestCase):
    def setUp(self):
        self.a1, self.a2, self.mgr = mk("a1@x.com"), mk("a2@x.com"), mk("m@x.com", "manager")
        self.l1 = Lead.objects.create(phone="+919000000001", assigned_to=self.a1)
        self.l2 = Lead.objects.create(phone="+919000000002", assigned_to=self.a2)

    def test_agent_sees_only_own_leads(self):
        self.client.force_authenticate(self.a1)
        ids = [l["id"] for l in self.client.get("/api/leads/").json()["results"]]
        self.assertEqual(ids, [self.l1.id])
        self.assertEqual(self.client.get(f"/api/leads/{self.l2.id}/").status_code, 404)

    def test_only_manager_can_assign(self):
        self.client.force_authenticate(self.a1)
        self.assertEqual(self.client.post(f"/api/leads/{self.l1.id}/assign/", {"agent": self.a2.id}).status_code, 403)
        self.client.force_authenticate(self.mgr)
        self.assertEqual(self.client.post(f"/api/leads/{self.l1.id}/assign/", {"agent": self.a2.id}).status_code, 200)

    def test_status_update_logged(self):
        self.client.force_authenticate(self.a1)
        r = self.client.post(f"/api/leads/{self.l1.id}/activities/", {"body": "Wants 3BHK", "status": "interested"})
        self.assertEqual(r.status_code, 201)
        self.l1.refresh_from_db()
        self.assertEqual(self.l1.status, "interested")

    def test_login_lockout_message_and_audit(self):
        r = self.client.post("/api/auth/login/", {"email": "a1@x.com", "password": "wrong"})
        self.assertEqual(r.status_code, 403)
        from core.models import AuditLog
        self.assertTrue(AuditLog.objects.filter(action="auth.login_failed").exists())


@override_settings(S3_BUCKET="b", RECORDING_MAX_BYTES=1000)
class RecordingTests(APITestCase):
    def setUp(self):
        self.a1, self.a2 = mk("a1@x.com"), mk("a2@x.com")
        self.lead = Lead.objects.create(phone="+919000000001", assigned_to=self.a1)

    def test_upload_flow_and_access_control(self):
        self.client.force_authenticate(self.a1)
        with mock.patch("recordings.views.storage.presign_upload", return_value={"url": "u", "fields": {}}):
            r = self.client.post("/api/recordings/init/", {"lead": self.lead.id, "content_type": "audio/mp4",
                                                          "duration_seconds": 61, "consent_announced": True}, format="json")
        self.assertEqual(r.status_code, 201)
        rid = r.json()["id"]
        with mock.patch("recordings.views.storage.head", return_value={"ContentLength": 500, "ETag": '"abc"'}):
            self.assertEqual(self.client.post(f"/api/recordings/{rid}/complete/").status_code, 200)
        self.assertEqual(Recording.objects.get().status, "uploaded")
        with mock.patch("recordings.views.storage.presign_download", return_value="https://s3/x"):
            self.assertEqual(self.client.get(f"/api/recordings/{rid}/url/").status_code, 200)
            self.client.force_authenticate(self.a2)
            self.assertEqual(self.client.get(f"/api/recordings/{rid}/url/").status_code, 404)

    def test_rejects_non_audio_and_other_agents_lead(self):
        self.client.force_authenticate(self.a1)
        bad = self.client.post("/api/recordings/init/", {"lead": self.lead.id, "content_type": "text/html"}, format="json")
        self.assertEqual(bad.status_code, 400)
        self.client.force_authenticate(self.a2)
        other = self.client.post("/api/recordings/init/", {"lead": self.lead.id, "content_type": "audio/mp4"}, format="json")
        self.assertEqual(other.status_code, 400)

    def test_oversize_rejected_on_complete(self):
        self.client.force_authenticate(self.a1)
        with mock.patch("recordings.views.storage.presign_upload", return_value={}):
            rid = self.client.post("/api/recordings/init/", {"lead": self.lead.id, "content_type": "audio/mp4"},
                                   format="json").json()["id"]
        with mock.patch("recordings.views.storage.head", return_value={"ContentLength": 5000}):
            self.assertEqual(self.client.post(f"/api/recordings/{rid}/complete/").status_code, 400)


@override_settings(S3_BUCKET="b", EXOTEL_SID="s", EXOTEL_API_KEY="k", EXOTEL_API_TOKEN="t", EXOTEL_CALLER_ID="0800",
                   TELEPHONY_WEBHOOK_SECRET="sec", PUBLIC_API_URL="https://x")
class TelephonyTests(APITestCase):
    def setUp(self):
        self.a1 = mk("a1@x.com")
        self.a1.phone = "9000000099"
        self.a1.save()
        self.lead = Lead.objects.create(phone="+919000000001", assigned_to=self.a1)

    def test_call_then_webhook_stores_recording(self):
        self.client.force_authenticate(self.a1)
        with mock.patch("recordings.telephony.requests.post") as p:
            p.return_value.json.return_value = {"Call": {"Sid": "CA1"}}
            self.assertEqual(self.client.post(f"/api/leads/{self.lead.id}/call/").status_code, 202)
        self.client.force_authenticate(None)
        self.assertEqual(self.client.post("/webhooks/telephony/?secret=bad", {"CallSid": "CA1"}).status_code, 403)
        with mock.patch("recordings.telephony.fetch_recording", return_value=b"mp3data"), \
             mock.patch("recordings.telephony.store", return_value={"ETag": '"e"'}):
            r = self.client.post("/webhooks/telephony/?secret=sec",
                                 {"CallSid": "CA1", "Status": "completed", "RecordingUrl": "https://recordings.exotel.com/a.mp3", "Duration": "75"})
        self.assertEqual(r.status_code, 200)
        rec = Recording.objects.get()
        self.assertEqual((rec.source, rec.duration_seconds, rec.status), ("telephony", 75, "uploaded"))

    def test_ssrf_host_blocked(self):
        from recordings import telephony
        with self.assertRaises(ValueError):
            telephony.fetch_recording("https://169.254.169.254/latest/meta-data")
