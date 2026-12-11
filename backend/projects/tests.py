"""Projects, brochure uploads, share links and own-phone WhatsApp."""
from unittest import mock

from rest_framework.test import APITestCase

from accounts.models import User
from automation.models import Notification
from core.dynamic import invalidate
from core.crypto import encrypt
from core.models import IntegrationSetting
from leads.models import Activity, Lead
from leads.services import ingest_lead
from whatsapp.models import WhatsAppMessage

from .models import DocumentShare, Project, ProjectDocument


def mk(email, role="agent"):
    return User.objects.create_user(email=email, password="x" * 14, name=email.split("@")[0], role=role)


class Base(APITestCase):
    def setUp(self):
        self.a1, self.a2, self.mgr = mk("a1@x.com"), mk("a2@x.com"), mk("m@x.com", "manager")
        self.lead, _ = ingest_lead(source=None, name="Ravi", phone="9876543210", assign_to=self.a1)
        self.proj = Project.objects.create(name="Green Meadows")
        self.doc = ProjectDocument.objects.create(project=self.proj, title="Brochure", s3_key="documents/p/1.pdf", filename="GM.pdf",
                                                  content_type="application/pdf", size_bytes=10, status="ready")


class ProjectTests(Base):
    def test_agents_read_managers_write(self):
        self.client.force_authenticate(self.a1)
        rows = self.client.get("/api/projects/").json()
        self.assertEqual(rows[0]["documents"][0]["title"], "Brochure")
        self.assertEqual(self.client.post("/api/projects/", {"name": "X"}).status_code, 403)
        self.client.force_authenticate(self.mgr)
        self.assertEqual(self.client.post("/api/projects/", {"name": "Lake View", "price_range": "₹20–40 L"}).status_code, 201)

    def test_upload_needs_storage_and_checks_type_and_size(self):
        self.client.force_authenticate(self.mgr)
        url = f"/api/projects/{self.proj.id}/documents/"
        self.assertEqual(self.client.post(url, {"content_type": "application/zip", "size": 10}).status_code, 400)
        self.assertEqual(self.client.post(url, {"content_type": "application/pdf", "size": 30 * 1024 * 1024}).status_code, 400)
        r = self.client.post(url, {"content_type": "application/pdf", "size": 100, "filename": "price.pdf"})
        self.assertEqual(r.status_code, 400)  # S3 is not connected in tests
        IntegrationSetting.objects.create(key="S3_BUCKET", value_encrypted=encrypt("bucket"))
        invalidate()
        with mock.patch("projects.views.storage.presign_upload", return_value={"url": "https://s3", "fields": {}}):
            r = self.client.post(url, {"content_type": "application/pdf", "size": 100, "filename": "price.pdf", "kind": "price_list"})
        self.assertEqual(r.status_code, 201, r.content)
        doc = ProjectDocument.objects.get(pk=r.json()["document"]["id"])
        self.assertTrue(doc.s3_key.startswith(f"documents/project-{self.proj.id}/"))
        self.assertEqual(doc.status, "pending")
        with mock.patch("projects.views.storage.head", return_value={"ContentLength": 99}):
            self.assertEqual(self.client.post(f"/api/documents/{doc.id}/complete/").json()["status"], "ready")
        invalidate()


@mock.patch("projects.views.storage.presign_download", return_value="https://s3.example/signed")
class ShareTests(Base):
    def share(self):
        self.client.force_authenticate(self.a1)
        r = self.client.post(f"/api/leads/{self.lead.id}/shares/", {"document": str(self.doc.id)})
        self.assertEqual(r.status_code, 201, r.content)
        return r.json()

    def test_share_open_counts_once_alerts_agent_and_skips_previews(self, _):
        s = self.share()
        self.assertEqual(s["path"], f"/api/public/d/{s['token']}")
        self.lead.refresh_from_db()
        self.assertEqual(self.lead.project, self.proj)  # sharing a brochure tags the lead with the project
        self.client.force_authenticate(None)
        r = self.client.get(s["path"] + "/", HTTP_USER_AGENT="WhatsApp/2.24")
        self.assertEqual(r.status_code, 302)
        self.assertEqual(DocumentShare.objects.get().opened_count, 0)  # link preview, not the customer
        Notification.objects.all().delete()
        for _ in range(2):
            r = self.client.get(s["path"] + "/", HTTP_USER_AGENT="Mozilla/5.0 (Linux; Android 14)")
            self.assertEqual(r["Location"], "https://s3.example/signed")
        sh = DocumentShare.objects.get()
        self.assertEqual(sh.opened_count, 2)
        self.assertEqual(Notification.objects.filter(user=self.a1, title__contains="opened").count(), 1)
        self.assertEqual(Activity.objects.filter(lead=self.lead, body__startswith="Customer opened").count(), 1)

    def test_switched_off_link_and_other_agents(self, _):
        s = self.share()
        self.client.patch(f"/api/shares/{s['id']}/", {"is_active": False}, format="json")
        self.client.force_authenticate(None)
        self.assertEqual(self.client.get(s["path"] + "/").status_code, 410)
        self.client.force_authenticate(self.a2)
        self.assertEqual(self.client.post(f"/api/leads/{self.lead.id}/shares/", {"document": str(self.doc.id)}).status_code, 404)
        self.doc.is_active = False
        self.doc.save()
        self.client.force_authenticate(self.a1)
        self.assertEqual(self.client.post(f"/api/leads/{self.lead.id}/shares/", {"document": str(self.doc.id)}).status_code, 400)


class PersonalWhatsAppTests(Base):
    def test_out_message_is_logged_and_opens_wa_me(self):
        self.client.force_authenticate(self.a1)
        r = self.client.post(f"/api/whatsapp/leads/{self.lead.id}/personal/", {"text": "Hello Ravi & family"})
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.json()["url"], "https://wa.me/919876543210?text=Hello%20Ravi%20%26%20family")
        m = WhatsAppMessage.objects.get()
        self.assertEqual((m.channel, m.direction, m.sent_by), ("personal", "out", self.a1))
        self.lead.refresh_from_db()
        self.assertIsNotNone(self.lead.first_contact_at)
        r = self.client.post(f"/api/whatsapp/leads/{self.lead.id}/personal/", {"text": "Will visit Sunday", "direction": "in"})
        self.assertNotIn("url", r.json())
        self.assertTrue(Activity.objects.filter(lead=self.lead, body__startswith="Customer replied").exists())
        # shows in the lead's WhatsApp history
        self.assertEqual(len(self.client.get(f"/api/whatsapp/leads/{self.lead.id}/messages/").json()["messages"]), 2)

    def test_only_own_leads_and_permission(self):
        self.client.force_authenticate(self.a2)
        self.assertEqual(self.client.post(f"/api/whatsapp/leads/{self.lead.id}/personal/", {"text": "hi"}).status_code, 404)
        from accounts.models import RolePermission
        from accounts import rbac
        RolePermission.objects.create(role="agent", perm="whatsapp.personal", allowed=False)
        rbac.invalidate()
        self.client.force_authenticate(self.a1)
        self.assertEqual(self.client.post(f"/api/whatsapp/leads/{self.lead.id}/personal/", {"text": "hi"}).status_code, 403)
        rbac.invalidate()

    def test_quick_messages_seeded(self):
        self.client.force_authenticate(self.a1)
        self.assertTrue(any("{link}" in q["body"] for q in self.client.get("/api/whatsapp/quick-messages/").json()))
