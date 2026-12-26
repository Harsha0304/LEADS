from unittest import mock

from rest_framework.test import APITestCase

from accounts import rbac
from accounts.models import RolePermission, User
from core.crypto import encrypt
from core.dynamic import conf, invalidate
from core.models import AuditLog, IntegrationSetting


def mk(email, role="agent"):
    return User.objects.create_user(email=email, password="x" * 14, name=email.split("@")[0], role=role)


class RbacTests(APITestCase):
    def setUp(self):
        rbac.invalidate()
        invalidate()
        self.adm, self.mgr, self.ag = mk("ad@x.com", "admin"), mk("m@x.com", "manager"), mk("a@x.com")

    def login(self, email, client=None):
        h = {"X-Client": client} if client else {}
        return self.client.post("/api/auth/login/", {"email": email, "password": "x" * 14}, format="json", headers=h)

    def test_me_lists_permissions_per_role(self):
        r = self.login("a@x.com").json()["user"]["permissions"]
        self.assertIn("whatsapp.send", r)
        self.assertNotIn("leads.assign", r)
        self.assertNotIn("leads.claim", self.login("ad@x.com").json()["user"]["permissions"])  # claiming was removed
        self.assertNotIn("reports.view", r)
        self.assertNotIn("integrations.manage", self.login("m@x.com").json()["user"]["permissions"])
        self.assertIn("integrations.manage", self.login("ad@x.com").json()["user"]["permissions"])

    def test_admin_can_block_a_role_from_the_app_or_web(self):
        self.assertEqual(self.login("a@x.com", "app").status_code, 200)
        self.client.force_authenticate(self.adm)
        self.assertEqual(self.client.post("/api/auth/roles/", {"role": "agent", "perm": "access.web", "allowed": False}, format="json").status_code, 200)
        self.client.force_authenticate(None)
        r = self.login("a@x.com")  # website
        self.assertEqual(r.status_code, 403)
        self.assertIn("desktop website", r.json()["detail"])
        self.assertEqual(self.login("a@x.com", "app").status_code, 200)
        self.assertTrue(AuditLog.objects.filter(action="auth.login_blocked").exists())

    def test_only_admin_edits_roles_and_admin_role_is_fixed(self):
        self.client.force_authenticate(self.mgr)
        self.assertEqual(self.client.get("/api/auth/roles/").status_code, 403)
        self.client.force_authenticate(self.adm)
        self.assertEqual(self.client.post("/api/auth/roles/", {"role": "admin", "perm": "users.manage", "allowed": False}, format="json").status_code, 400)
        self.assertEqual(self.client.post("/api/auth/roles/", {"role": "manager", "perm": "integrations.manage", "allowed": True}, format="json").status_code, 400)

    def test_permission_change_takes_effect_for_endpoints(self):
        self.client.force_authenticate(self.mgr)
        self.assertEqual(self.client.get("/api/reports/team/").status_code, 200)
        self.client.force_authenticate(self.adm)
        self.client.post("/api/auth/roles/", {"role": "manager", "perm": "reports.view", "allowed": False}, format="json")
        self.client.force_authenticate(self.mgr)
        self.assertEqual(self.client.get("/api/reports/team/").status_code, 403)
        self.assertTrue(RolePermission.objects.filter(role="manager", perm="reports.view", allowed=False).exists())

    def test_agent_cannot_reach_admin_areas(self):
        self.client.force_authenticate(self.ag)
        for url in ["/api/auth/users/", "/api/auth/roles/", "/api/admin/integrations/", "/api/audit/", "/api/attendance/report/", "/api/reports/handling/"]:
            self.assertEqual(self.client.get(url).status_code, 403, url)


class IntegrationTests(APITestCase):
    def setUp(self):
        rbac.invalidate()
        invalidate()
        self.adm, self.mgr = mk("ad@x.com", "admin"), mk("m@x.com", "manager")

    def test_manager_cannot_open_integrations(self):
        self.client.force_authenticate(self.mgr)
        self.assertEqual(self.client.get("/api/admin/integrations/").status_code, 403)
        self.assertEqual(self.client.patch("/api/admin/integrations/", {"values": {"S3_BUCKET": "x"}}, format="json").status_code, 403)

    def test_secrets_are_encrypted_write_only_and_used(self):
        self.client.force_authenticate(self.adm)
        r = self.client.patch("/api/admin/integrations/", {"values": {"WHATSAPP_TOKEN": "EAAB-super-secret-token-1234", "WHATSAPP_PHONE_NUMBER_ID": "98765"}}, format="json")
        self.assertEqual(r.status_code, 200)
        raw = IntegrationSetting.objects.get(key="WHATSAPP_TOKEN").value_encrypted
        self.assertNotIn("super-secret", raw)
        self.assertNotIn("super-secret", r.content.decode())  # never returned
        wa = [g for g in r.json()["groups"] if g["id"] == "whatsapp"][0]
        tok = [f for f in wa["fields"] if f["key"] == "WHATSAPP_TOKEN"][0]
        self.assertEqual((tok["set"], tok["value"], tok["source"]), (True, "••••1234", "ui"))
        self.assertEqual(conf.WHATSAPP_TOKEN, "EAAB-super-secret-token-1234")
        from whatsapp import client
        self.assertTrue(client.configured())
        log = AuditLog.objects.get(action="integrations.changed")
        self.assertEqual(sorted(log.meta["keys"]), ["WHATSAPP_PHONE_NUMBER_ID", "WHATSAPP_TOKEN"])
        self.assertNotIn("super-secret", str(log.meta))

    def test_blank_keeps_value_and_null_clears(self):
        self.client.force_authenticate(self.adm)
        self.client.patch("/api/admin/integrations/", {"values": {"S3_BUCKET": "bkt"}}, format="json")
        self.client.patch("/api/admin/integrations/", {"values": {"S3_BUCKET": ""}}, format="json")
        self.assertEqual(conf.S3_BUCKET, "bkt")
        self.client.patch("/api/admin/integrations/", {"values": {"S3_BUCKET": None}}, format="json")
        self.assertFalse(conf.S3_BUCKET)
        self.assertEqual(self.client.patch("/api/admin/integrations/", {"values": {"NOT_A_KEY": "x"}}, format="json").status_code, 400)

    def test_whatsapp_connection_test(self):
        self.client.force_authenticate(self.adm)
        self.client.patch("/api/admin/integrations/", {"values": {"WHATSAPP_TOKEN": "tok", "WHATSAPP_PHONE_NUMBER_ID": "1"}}, format="json")
        with mock.patch("core.integrations.requests.get") as g:
            g.return_value = mock.Mock(status_code=200, json=lambda: {"verified_name": "CS Promoters", "display_phone_number": "+91 98765 43210", "quality_rating": "GREEN"})
            r = self.client.post("/api/admin/integrations/test/", {"group": "whatsapp"}, format="json").json()
        self.assertTrue(r["ok"])
        self.assertIn("CS Promoters", r["message"])
        with mock.patch("core.integrations.requests.get") as g:
            g.return_value = mock.Mock(status_code=401, json=lambda: {"error": {"message": "Invalid OAuth access token"}})
            r = self.client.post("/api/admin/integrations/test/", {"group": "whatsapp"}, format="json").json()
        self.assertEqual((r["ok"], r["message"]), (False, "Invalid OAuth access token"))

    def test_s3_client_uses_ui_credentials(self):
        from recordings import storage
        self.client.force_authenticate(self.adm)
        self.client.patch("/api/admin/integrations/", {"values": {"S3_BUCKET": "b", "AWS_REGION": "ap-south-1", "AWS_ACCESS_KEY_ID": "AKIATEST12345", "AWS_SECRET_ACCESS_KEY": "s3cr3t-s3cr3t"}}, format="json")
        c = storage.s3()
        self.assertEqual(c._request_signer._credentials.access_key, "AKIATEST12345")


class OtherWorkerSavedTests(APITestCase):
    """gunicorn runs several workers and each keeps its own 8-second copy of the saved settings. A Save only
    refreshes the worker that handled it, so the next request can land on a worker that has not noticed yet.
    Here the DB row is written without telling this process, exactly as another worker's Save would."""
    URL = "/api/admin/integrations/"

    def setUp(self):
        rbac.invalidate()
        invalidate()
        self.client.force_authenticate(mk("ad@x.com", "admin"))
        self.client.get(self.URL)  # this worker now holds a fresh "nothing is saved" copy

    def other_worker_saves(self, key, value):
        IntegrationSetting.objects.update_or_create(key=key, defaults={"value_encrypted": encrypt(value)})

    def test_the_integrations_screen_shows_a_save_made_on_another_worker(self):
        self.other_worker_saves("S3_BUCKET", "the-bucket")
        s3 = next(g for g in self.client.get(self.URL).json()["groups"] if g["id"] == "s3")
        bucket = next(f for f in s3["fields"] if f["key"] == "S3_BUCKET")
        self.assertEqual((bucket["set"], bucket["value"], bucket["source"]), (True, "the-bucket", "ui"))

    def test_the_card_turns_connected_as_soon_as_every_field_is_saved(self):
        for key, value in {"S3_BUCKET": "b", "AWS_REGION": "ap-south-1", "AWS_ACCESS_KEY_ID": "AKIATEST12345", "AWS_SECRET_ACCESS_KEY": "s3cr3t-s3cr3t"}.items():
            self.other_worker_saves(key, value)
        s3 = next(g for g in self.client.get(self.URL).json()["groups"] if g["id"] == "s3")
        self.assertTrue(s3["configured"])

    def test_a_removal_made_on_another_worker_shows_too(self):
        self.other_worker_saves("S3_BUCKET", "the-bucket")
        invalidate()
        self.client.get(self.URL)  # this worker now holds a fresh copy that includes the bucket
        IntegrationSetting.objects.filter(key="S3_BUCKET").delete()
        s3 = next(g for g in self.client.get(self.URL).json()["groups"] if g["id"] == "s3")
        self.assertFalse(next(f for f in s3["fields"] if f["key"] == "S3_BUCKET")["set"])

    def test_test_connection_checks_what_was_just_saved_not_an_old_copy(self):
        self.other_worker_saves("S3_BUCKET", "the-bucket")
        with mock.patch("core.integrations._t_s3", side_effect=lambda: f"bucket={conf.S3_BUCKET}"):
            r = self.client.post(self.URL + "test/", {"group": "s3"}, format="json").json()
        self.assertEqual(r, {"ok": True, "message": "bucket=the-bucket"})
