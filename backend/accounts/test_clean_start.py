from io import StringIO
from unittest import mock

from django.core.management import CommandError, call_command
from django.test import TestCase
from django.utils import timezone

from accounts.models import User
from attendance.models import WorkSession
from automation.models import Notification
from core.models import AuditLog
from leads.models import FollowUp, Lead, LeadSource
from leads.services import ingest_lead
from recordings.models import CallLog
from whatsapp.models import QuickMessage, WhatsAppMessage

KEEP = "admin@cspromoters.in"
PW = "a-long-test-password-1"


def run(mode, **env):
    out = StringIO()
    with mock.patch.dict("os.environ", {"ADMIN_EMAIL": KEEP, "ADMIN_PASSWORD": PW, **env}):
        call_command("clean_start", mode=mode, stdout=out)
    return out.getvalue()


class CleanStartTests(TestCase):
    def setUp(self):
        self.agent = User.objects.create_user(email="agent1@demo.test", password="x" * 14, name="A", role="agent")
        User.objects.create_user(email="admin@demo.test", password="x" * 14, name="Ad", role="admin")
        src = LeadSource.objects.create(name="Website", kind="website")
        self.lead, _ = ingest_lead(source=src, name="Test", phone="9840012345")
        Lead.objects.filter(pk=self.lead.pk).update(assigned_to=self.agent)
        FollowUp.objects.create(lead=self.lead, agent=self.agent, due_at="2030-01-01T10:00Z")
        WhatsAppMessage.objects.create(lead=self.lead, direction="out", kind="text", body="hi")
        CallLog.objects.create(lead=self.lead, agent=self.agent)
        WorkSession.objects.create(user=self.agent, login_at=timezone.now(), last_seen=timezone.now())
        Notification.objects.create(user=self.agent, kind="new_lead", title="x")

    def test_preview_changes_nothing(self):
        out = run("preview")
        self.assertIn("delete Leads: 1", out)
        self.assertIn("agent1@demo.test", out)
        self.assertEqual(Lead.objects.count(), 1)
        self.assertEqual(User.objects.count(), 2)

    def test_apply_keeps_only_the_admin_and_config(self):
        run("apply-1")
        self.assertEqual(list(User.objects.values_list("email", "role")), [(KEEP, "admin")])
        self.assertTrue(User.objects.get().check_password(PW))
        for m in (Lead, FollowUp, WhatsAppMessage, CallLog, WorkSession, Notification):
            self.assertEqual(m.objects.count(), 0, m)
        self.assertTrue(LeadSource.objects.filter(name="Website").exists())
        self.assertTrue(QuickMessage.objects.exists())
        # the same value never runs twice (BDMS runs it on every deploy)
        User.objects.create_user(email="new@x.com", password="x" * 14, name="N", role="agent")
        self.assertIn("already applied", run("apply-1"))
        self.assertTrue(User.objects.filter(email="new@x.com").exists())
        self.assertEqual(AuditLog.objects.filter(action="system.clean_start").count(), 1)

    def test_apply_without_password_deletes_nothing(self):
        with self.assertRaises(CommandError):
            run("apply-2", ADMIN_PASSWORD="short")
        self.assertEqual(Lead.objects.count(), 1)

    def test_no_env_means_no_op(self):
        with mock.patch.dict("os.environ", {"CLEAN_START": ""}):
            call_command("seed_live", stdout=StringIO())
        self.assertEqual(Lead.objects.count(), 1)
