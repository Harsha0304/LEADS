from unittest import mock

from django.utils import timezone
from rest_framework.test import APITestCase

from accounts import rbac
from accounts.models import RolePermission, User
from core.models import AuditLog
from leads.models import Activity, FollowUp, Lead
from recordings.models import CallLog, Recording
from whatsapp.models import WhatsAppMessage


def mk(email, role):
    return User.objects.create_user(email=email, password="x" * 14, name=email.split("@")[0], role=role)


class AdminDeleteTests(APITestCase):
    """Only an admin may permanently delete a lead or a call recording, and it is always audit-logged."""

    def setUp(self):
        self.admin, self.manager, self.agent = mk("ad@x.com", "admin"), mk("mg@x.com", "manager"), mk("ag@x.com", "agent")
        self.lead = Lead.objects.create(name="Ravi", phone="+919000000001", assigned_to=self.agent)
        Activity.objects.create(lead=self.lead, kind="note", body="hi", user=self.agent)
        FollowUp.objects.create(lead=self.lead, agent=self.agent, due_at=timezone.now())
        WhatsAppMessage.objects.create(lead=self.lead, direction="out", kind="text", body="hi")
        CallLog.objects.create(lead=self.lead, agent=self.agent, provider_sid="sid-1")
        self.rec = Recording.objects.create(lead=self.lead, agent=self.agent, s3_key="recordings/a.m4a", content_type="audio/mp4",
                                            started_at=timezone.now(), status="uploaded")

    def test_manager_and_agent_cannot_delete(self):
        for u in (self.manager, self.agent):
            self.client.force_authenticate(u)
            self.assertEqual(self.client.delete(f"/api/leads/{self.lead.pk}/").status_code, 403)
            self.assertEqual(self.client.delete(f"/api/recordings/{self.rec.pk}/").status_code, 403)
        self.assertTrue(Lead.objects.filter(pk=self.lead.pk).exists())
        self.assertTrue(Recording.objects.filter(pk=self.rec.pk).exists())

    def test_the_permission_cannot_be_granted_to_managers(self):
        RolePermission.objects.create(role="manager", perm="records.delete", allowed=True)
        rbac.invalidate()
        self.assertFalse(self.manager.can("records.delete"))
        self.client.force_authenticate(self.manager)
        self.assertEqual(self.client.delete(f"/api/leads/{self.lead.pk}/").status_code, 403)

    def test_admin_deletes_a_lead_with_everything_attached(self):
        self.client.force_authenticate(self.admin)
        with mock.patch("leads.erase.storage.delete", return_value=True) as rm:
            r = self.client.delete(f"/api/leads/{self.lead.pk}/")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()["files_kept"], 0)
        rm.assert_called_once_with("recordings/a.m4a")
        self.assertFalse(Lead.objects.exists())
        for m in (Activity, FollowUp, WhatsAppMessage, CallLog, Recording):
            self.assertFalse(m.objects.exists(), m.__name__)
        log = AuditLog.objects.get(action="lead.deleted")
        self.assertEqual((log.user, log.object_id, log.meta["phone"]), (self.admin, str(self.lead.pk), "+919000000001"))

    def test_admin_deletes_one_recording_and_is_told_when_the_file_stays(self):
        self.client.force_authenticate(self.admin)
        with mock.patch("leads.erase.storage.delete", return_value=False):
            r = self.client.delete(f"/api/recordings/{self.rec.pk}/")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json(), {"deleted": True, "file_deleted": False})
        self.assertFalse(Recording.objects.exists())
        self.assertTrue(Lead.objects.filter(pk=self.lead.pk).exists())
        self.assertTrue(AuditLog.objects.get(action="recording.deleted").meta["file_kept"])

    def test_storage_delete_never_raises(self):
        from recordings import storage
        with mock.patch.object(storage, "configured", return_value=True), \
             mock.patch.object(storage, "s3", side_effect=RuntimeError("AccessDenied")):
            self.assertFalse(storage.delete("recordings/a.m4a"))
        with mock.patch.object(storage, "configured", return_value=False):
            self.assertFalse(storage.delete("recordings/a.m4a"))
