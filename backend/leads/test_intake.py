"""Lead sources, the public enquiry form, CSV import, adding leads by hand and follow-ups."""
from datetime import timedelta

from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from rest_framework.test import APITestCase

from accounts.models import User
from automation import engine
from automation.models import AutomationSettings, Notification
from leads.models import Activity, FollowUp, Lead, LeadSource
from leads.services import ingest_lead
from projects.models import Project


def mk(email, role="agent"):
    return User.objects.create_user(email=email, password="x" * 14, name=email.split("@")[0], role=role)


class Base(APITestCase):
    def setUp(self):
        self.a1, self.a2 = mk("a1@x.com"), mk("a2@x.com")
        self.mgr, self.admin = mk("m@x.com", "manager"), mk("ad@x.com", "admin")


class SourceTests(Base):
    def test_admin_creates_website_form_and_only_admin_sees_token(self):
        self.client.force_authenticate(self.admin)
        r = self.client.post("/api/sources/", {"name": "Diwali landing page", "kind": "website"})
        self.assertEqual(r.status_code, 201)
        self.assertTrue(r.json()["token"])
        self.assertEqual(self.client.post("/api/sources/", {"name": "x", "kind": "meta"}).status_code, 400)
        self.client.force_authenticate(self.a1)
        rows = self.client.get("/api/sources/").json()
        self.assertTrue(any(s["name"] == "Diwali landing page" for s in rows), rows)
        self.assertTrue(all("token" not in s for s in rows))
        self.assertEqual(self.client.post("/api/sources/", {"name": "y", "kind": "manual"}).status_code, 403)

    def test_rotating_the_token_stops_the_old_form(self):
        src = LeadSource.objects.create(name="LP", kind="website")
        old = src.token
        self.client.force_authenticate(self.admin)
        self.client.post(f"/api/sources/{src.id}/new-token/")
        self.client.force_authenticate(None)
        self.assertEqual(self.client.get(f"/api/public/forms/{old}/").status_code, 404)


class PublicFormTests(Base):
    def setUp(self):
        super().setUp()
        self.src = LeadSource.objects.create(name="Instagram LP", kind="website")
        self.proj = Project.objects.create(name="Green Meadows", location="Oragadam")

    def test_form_creates_a_lead_with_project_and_campaign(self):
        r = self.client.get(f"/api/public/forms/{self.src.token}/")
        self.assertEqual(r.json()["projects"][0]["name"], "Green Meadows")
        r = self.client.post(f"/api/public/forms/{self.src.token}/", {"name": "Priya", "phone": "98400 12345", "project": self.proj.id,
                                                                     "consent": "1", "utm_campaign": "diwali-plots"})
        self.assertEqual(r.status_code, 201)
        lead = Lead.objects.get()
        self.assertEqual((lead.phone, lead.project, lead.campaign, lead.source), ("+919840012345", self.proj, "diwali-plots", self.src))
        self.assertEqual({n.user for n in Notification.objects.filter(kind="new_lead", lead=lead)}, {self.mgr, self.admin})

    def test_form_needs_consent_and_a_phone_and_ignores_bots(self):
        url = f"/api/public/forms/{self.src.token}/"
        self.assertEqual(self.client.post(url, {"name": "A", "phone": "9840012345"}).status_code, 400)
        self.assertEqual(self.client.post(url, {"name": "A", "phone": "12", "consent": "1"}).status_code, 400)
        self.assertEqual(self.client.post(url, {"name": "Bot", "phone": "9840012345", "consent": "1", "website_hp": "x"}).status_code, 201)
        self.assertFalse(Lead.objects.exists())

    def test_switched_off_form_is_gone(self):
        self.src.is_active = False
        self.src.save()
        self.assertEqual(self.client.get(f"/api/public/forms/{self.src.token}/").status_code, 404)


META_CSV = ("id\tcreated_time\tad_name\tcampaign_name\tform_name\tis_organic\tfull_name\tphone_number\tcity\twhat_is_your_budget?\n"
            "l:111\t2026-12-01\tAd 1\tDiwali Plots\tForm A\tfalse\tRavi Kumar\tp:+919876543210\tChennai\t20-30L\n"
            "l:222\t2026-12-01\tAd 1\tDiwali Plots\tForm A\tfalse\tAnu\tp:+919876500000\tChengalpattu\t\n"
            "l:333\t2026-12-01\tAd 1\tDiwali Plots\tForm A\tfalse\tNo Phone\t\tChennai\t\n"
            "l:444\t2026-12-01\tAd 1\tDiwali Plots\tForm A\tfalse\tRavi again\tp:+919876543210\tChennai\t\n").encode("utf-16")


class ImportTests(Base):
    def upload(self, data, **extra):
        return self.client.post("/api/leads/import/", {"file": SimpleUploadedFile("leads.csv", data, "text/csv"), **extra}, format="multipart")

    def test_meta_export_preview_then_import(self):
        existing, _ = ingest_lead(source=None, name="Old", phone="9876500000")
        self.client.force_authenticate(self.mgr)
        r = self.upload(META_CSV)
        self.assertEqual(r.status_code, 200, r.content)
        d = r.json()
        self.assertEqual(d["source"], "Meta Lead Ads")
        self.assertEqual(d["counts"], {"new": 1, "duplicate": 2, "invalid": 1})
        self.assertEqual(Lead.objects.count(), 1)  # preview saves nothing
        Notification.objects.all().delete()
        r = self.upload(META_CSV, commit="1")
        self.assertEqual(r.json()["created"], 1)
        ravi = Lead.objects.get(phone="+919876543210")
        self.assertEqual((ravi.name, ravi.campaign, ravi.budget, ravi.external_id), ("Ravi Kumar", "Diwali Plots", "20-30L", "meta:111"))
        self.assertTrue(Activity.objects.filter(lead=existing, body__startswith="Repeat enquiry").exists())
        # one summary for the other people who assign leads, not one per lead; agents hear only when a lead is given to them
        self.assertEqual([n.user for n in Notification.objects.all()], [self.admin])
        # importing the same file again adds nothing
        self.assertEqual(self.upload(META_CSV, commit="1").json()["created"], 0)

    def test_plain_csv_and_permissions(self):
        csv = b"Name,Mobile,City\nKavi,9000000001,Madurai\n"
        self.client.force_authenticate(self.a1)
        self.assertEqual(self.upload(csv).status_code, 403)
        self.client.force_authenticate(self.mgr)
        self.assertEqual(self.upload(csv, commit="1").json()["created"], 1)
        self.assertEqual(Lead.objects.get().source.name, "CSV import")
        r = self.upload(b"PK\x03\x04junk")
        self.assertIn("Excel", str(r.json()["file"]))


class ManualAddTests(Base):
    def test_agent_adds_own_walk_in_with_first_follow_up(self):
        walk_in = LeadSource.objects.get(name="Walk-in")
        proj = Project.objects.create(name="Lake View")
        self.client.force_authenticate(self.a1)
        due = (timezone.now() + timedelta(days=1)).isoformat()
        r = self.client.post("/api/leads/", {"name": "Suresh", "phone": "9840011111", "source": walk_in.id, "project": proj.id,
                                             "followup_at": due, "followup_kind": "site_visit"})
        self.assertEqual(r.status_code, 201, r.content)
        lead = Lead.objects.get()
        self.assertEqual((lead.assigned_to, lead.source, lead.project), (self.a1, walk_in, proj))
        self.assertEqual(lead.followups.get().kind, "site_visit")
        self.assertIsNotNone(lead.next_followup_at)
        self.assertFalse(Notification.objects.filter(user=self.a1).exists())  # not alerted about their own lead
        self.assertTrue(Notification.objects.filter(user=self.mgr, lead=lead).exists())

    def test_duplicate_number_is_refused_with_a_pointer(self):
        lead, _ = ingest_lead(source=None, name="Ravi", phone="9876543210")
        Lead.objects.filter(pk=lead.pk).update(assigned_to=self.a2)
        self.client.force_authenticate(self.a1)
        r = self.client.post("/api/leads/", {"name": "R", "phone": "+91 98765 43210"})
        self.assertEqual(r.status_code, 409)
        self.assertIsNone(r.json()["lead"])  # someone else's lead: not opened for this agent
        self.assertIn("a2", r.json()["detail"])
        self.client.force_authenticate(self.mgr)
        self.assertEqual(self.client.post("/api/leads/", {"phone": "9876543210"}).json()["lead"], lead.pk)
        self.assertEqual(Lead.objects.count(), 1)

    def test_manager_can_assign_on_create(self):
        self.client.force_authenticate(self.mgr)
        r = self.client.post("/api/leads/", {"name": "N", "phone": "9840022222", "assign_to": self.a2.id})
        self.assertEqual(r.json()["assigned_to"], self.a2.id)
        self.assertEqual(Lead.objects.get().source.name, "Manual entry")


class FollowUpTests(Base):
    def setUp(self):
        super().setUp()
        self.lead, _ = ingest_lead(source=None, name="Ravi", phone="9876543210", assign_to=self.a1)
        self.client.force_authenticate(self.a1)

    def schedule(self, minutes, kind="call"):
        due = (timezone.now() + timedelta(minutes=minutes)).isoformat()
        r = self.client.post(f"/api/leads/{self.lead.id}/followup/", {"due_at": due, "kind": kind, "note": "call"})
        self.assertEqual(r.status_code, 201, r.content)
        return FollowUp.objects.get(pk=r.json()["id"])

    def test_early_and_due_reminders_and_rescheduling_rearms_them(self):
        fu = self.schedule(10)
        Notification.objects.all().delete()
        engine.run_cycle()
        self.assertTrue(Notification.objects.filter(user=self.a1, title__startswith="In ").exists())
        engine.run_cycle(timezone.now() + timedelta(minutes=11))
        self.assertTrue(Notification.objects.filter(user=self.a1, title__startswith="Follow-up due").exists())
        fu.refresh_from_db()
        self.assertIsNotNone(fu.reminded_at)
        later = (timezone.now() + timedelta(hours=2)).isoformat()
        self.client.patch(f"/api/followups/{fu.id}/", {"due_at": later}, format="json")
        fu.refresh_from_db()
        self.assertIsNone(fu.reminded_at)
        self.assertIsNone(fu.early_reminded_at)

    def test_done_with_outcome_and_next_follow_up(self):
        fu = self.schedule(-5)
        nxt = (timezone.now() + timedelta(days=2)).isoformat()
        r = self.client.patch(f"/api/followups/{fu.id}/", {"done": True, "outcome": "interested", "outcome_note": "wants 2 plots",
                                                            "next_due_at": nxt, "next_kind": "site_visit"}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()["outcome"], "interested")
        open_ = self.lead.followups.filter(done=False).get()
        self.assertEqual(open_.kind, "site_visit")
        self.lead.refresh_from_db()
        self.assertEqual(self.lead.next_followup_at, open_.due_at)
        self.assertTrue(Activity.objects.filter(lead=self.lead, body__contains="wants 2 plots").exists())

    def test_setting_can_require_the_next_follow_up(self):
        s = AutomationSettings.get()
        s.require_next_followup = True
        s.save()
        fu = self.schedule(-5)
        self.assertEqual(self.client.patch(f"/api/followups/{fu.id}/", {"done": True}, format="json").status_code, 400)
        Lead.objects.filter(pk=self.lead.pk).update(status="lost")
        self.assertEqual(self.client.patch(f"/api/followups/{fu.id}/", {"done": True}, format="json").status_code, 200)

    def test_delete_and_lists(self):
        fu = self.schedule(60 * 48)
        self.assertEqual(len(self.client.get("/api/followups/?when=upcoming").json()), 1)
        self.client.force_authenticate(self.a2)
        self.assertEqual(self.client.delete(f"/api/followups/{fu.id}/").status_code, 404)
        self.client.force_authenticate(self.a1)
        self.assertEqual(self.client.delete(f"/api/followups/{fu.id}/").status_code, 204)
        self.lead.refresh_from_db()
        self.assertIsNone(self.lead.next_followup_at)

    def test_automations_run_from_the_notification_poll_once_a_minute(self):
        self.schedule(-1)
        Notification.objects.all().delete()
        self.client.get("/api/notifications/")
        self.assertEqual(Notification.objects.filter(kind="followup").count(), 1)
        self.assertIsNotNone(AutomationSettings.get().last_cycle_at)
        self.assertFalse(engine.maybe_run_cycle())  # a second poll in the same minute does nothing
