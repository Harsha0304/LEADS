import csv
import hashlib
import hmac
import io
import json
from datetime import timedelta
from decimal import Decimal
from unittest import mock

from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from accounts.models import User
from automation import engine
from automation.models import AutomationSettings, IncentivePlan, Notification
from leads.models import Activity, Lead, LeadSource
from leads.services import ingest_lead
from whatsapp.models import WhatsAppMessage, WhatsAppTemplate


def mk(email, role="agent"):
    return User.objects.create_user(email=email, password="x" * 14, name=email.split("@")[0], role=role)


class NewLeadsAndPrivacyTests(APITestCase):
    def setUp(self):
        self.a1, self.a2, self.mgr = mk("a1@x.com"), mk("a2@x.com"), mk("m@x.com", "manager")
        self.src = LeadSource.objects.create(name="LP", kind="website")

    def test_only_managers_hear_about_a_new_lead_and_they_assign_it(self):
        lead, _ = ingest_lead(source=self.src, name="Ravi", phone="9876543210")
        self.assertIsNone(lead.assigned_to)
        alerts = Notification.objects.filter(kind="new_lead", lead=lead)
        self.assertEqual([n.user for n in alerts], [self.mgr])
        self.client.force_authenticate(self.mgr)
        self.assertEqual(self.client.get("/api/leads/?pool=1").json()["count"], 1)
        self.assertEqual(self.client.post(f"/api/leads/{lead.id}/assign/", {"agent": self.a1.id}).status_code, 200)
        self.assertEqual(self.client.get("/api/leads/?pool=1").json()["count"], 0)
        self.assertFalse(alerts.filter(user=self.mgr, is_read=False).exists())  # dealt with
        self.assertTrue(alerts.filter(user=self.a1, is_read=False).exists())    # the new owner is told
        self.client.force_authenticate(self.a1)
        self.assertEqual(self.client.get(f"/api/leads/{lead.id}/").status_code, 200)

    def test_agents_cannot_see_or_take_a_new_lead(self):
        lead, _ = ingest_lead(source=self.src, name="Ravi", phone="9876543210")
        self.client.force_authenticate(self.a1)
        self.assertEqual(self.client.get("/api/leads/?pool=1").json()["count"], 0)
        self.assertEqual(self.client.get("/api/leads/").json()["count"], 0)
        self.assertEqual(self.client.get(f"/api/leads/{lead.id}/").status_code, 404)
        self.assertEqual(self.client.post(f"/api/leads/{lead.id}/activities/", {"body": "x"}).status_code, 404)
        self.assertEqual(self.client.post(f"/api/leads/{lead.id}/claim/").status_code, 404)  # older app versions still call this
        self.assertEqual(self.client.post(f"/api/leads/{lead.id}/assign/", {"agent": self.a1.id}).status_code, 403)
        lead.refresh_from_db()
        self.assertIsNone(lead.assigned_to)

    def test_phone_masked_for_agents_not_managers(self):
        lead, _ = ingest_lead(source=self.src, name="Ravi", phone="9876543210")
        Lead.objects.filter(pk=lead.pk).update(assigned_to=self.a1)
        self.client.force_authenticate(self.a1)
        d = self.client.get(f"/api/leads/{lead.id}/").json()
        self.assertNotIn("9876543210", json.dumps(d))
        self.assertFalse(d["phone_visible"])
        self.assertEqual(self.client.get("/api/leads/?search=98765").json()["count"], 0)  # can't enumerate digits
        self.client.force_authenticate(self.mgr)
        self.assertIn("9876543210", self.client.get(f"/api/leads/{lead.id}/").json()["phone"])

    def test_masking_can_be_turned_off(self):
        s = AutomationSettings.get()
        s.mask_phone_for_agents = False
        s.save()
        lead, _ = ingest_lead(source=self.src, name="Ravi", phone="9876543210")
        Lead.objects.filter(pk=lead.pk).update(assigned_to=self.a1)
        self.client.force_authenticate(self.a1)
        self.assertIn("9876543210", self.client.get(f"/api/leads/{lead.id}/").json()["phone"])


class AutomationTests(APITestCase):
    def setUp(self):
        self.a1, self.mgr = mk("a1@x.com"), mk("m@x.com", "manager")
        self.src = LeadSource.objects.create(name="Meta Lead Ads", kind="meta")

    def test_new_leads_are_never_assigned_automatically(self):
        lead, _ = ingest_lead(source=self.src, name="R", phone="9876543210")
        Lead.objects.filter(pk=lead.pk).update(created_at=timezone.now() - timedelta(days=3))
        engine.run_cycle()
        lead.refresh_from_db()
        self.assertIsNone(lead.assigned_to)

    def test_sla_alert_once(self):
        lead, _ = ingest_lead(source=self.src, name="R", phone="9876543210", assign_to=self.a1)
        Lead.objects.filter(pk=lead.pk).update(assigned_at=timezone.now() - timedelta(minutes=30))
        self.assertEqual(engine.run_cycle()["sla_alerts"], 1)
        self.assertEqual(engine.run_cycle()["sla_alerts"], 0)
        self.assertTrue(Notification.objects.filter(user=self.mgr, kind="sla").exists())

    @override_settings(WHATSAPP_TOKEN="t", WHATSAPP_PHONE_NUMBER_ID="1")
    def test_welcome_message_uses_campaign_rule(self):
        from automation.models import CampaignRule
        default = WhatsAppTemplate.objects.create(name="welcome", body="Hi {{1}}", variables=["name"])
        villa = WhatsAppTemplate.objects.create(name="villa_promo", body="Hi {{1}}, villas!", variables=["first_name"])
        s = AutomationSettings.get()
        s.welcome_enabled, s.welcome_template = True, default
        s.save()
        CampaignRule.objects.create(keyword="villa", template=villa)
        with mock.patch("whatsapp.client.requests.post") as p:
            p.return_value = mock.Mock(status_code=200, content=b"x", json=lambda: {"messages": [{"id": "wamid.1"}]})
            ingest_lead(source=self.src, name="Ravi Kumar", phone="9876543210", campaign="Diwali Villa Launch")
        m = WhatsAppMessage.objects.get()
        self.assertEqual((m.template_name, m.automated, m.body), ("villa_promo", True, "Hi Ravi, villas!"))

    def test_followup_reminder(self):
        from leads.models import FollowUp
        lead, _ = ingest_lead(source=self.src, name="R", phone="9876543210")
        FollowUp.objects.create(lead=lead, agent=self.a1, due_at=timezone.now() - timedelta(minutes=1))
        self.assertEqual(engine.run_cycle()["followup_reminders"], 1)
        self.assertEqual(engine.run_cycle()["followup_reminders"], 0)


class LeadExportTests(APITestCase):
    URL = "/api/leads/export/"

    def setUp(self):
        self.a1, self.a2, self.mgr = mk("a1@x.com"), mk("a2@x.com"), mk("m@x.com", "manager")
        src = LeadSource.objects.create(name="LP", kind="website")
        Lead.objects.create(name="ரவி", phone="+919876543210", email="r@x.com", source=src, assigned_to=self.a1, status="won", deal_value=100)
        Lead.objects.create(name="=1+1", phone="+14155550100", assigned_to=self.a2)
        Lead.objects.create(name="Pool", phone="+919000000003")

    def rows(self, user, query=""):
        self.client.force_authenticate(user)
        r = self.client.get(self.URL + query)
        self.assertEqual(r.status_code, 200)
        return list(csv.DictReader(io.StringIO(r.content.decode("utf-8-sig"))))

    def test_manager_gets_every_lead_with_numbers_and_it_is_logged(self):
        rows = {r["Name"]: r for r in self.rows(self.mgr)}
        self.assertEqual(set(rows), {"ரவி", "'=1+1", "Pool"})  # formulas are neutralised
        self.assertEqual((rows["ரவி"]["Phone"], rows["ரவி"]["Agent"], rows["ரவி"]["Status"]), ("9876543210", "a1", "Won"))
        self.assertEqual(rows["'=1+1"]["Phone"], "'+14155550100")
        from core.models import AuditLog
        self.assertEqual(AuditLog.objects.get(action="lead.exported").meta["count"], 3)

    def test_uses_the_same_filters_as_the_list(self):
        self.assertEqual([r["Name"] for r in self.rows(self.mgr, "?status=won")], ["ரவி"])
        self.assertEqual([r["Name"] for r in self.rows(self.mgr, "?pool=1")], ["Pool"])
        self.assertEqual([r["Name"] for r in self.rows(self.mgr, f"?assigned_to={self.a2.id}")], ["'=1+1"])
        self.assertEqual([r["Name"] for r in self.rows(self.mgr, "?search=98765")], ["ரவி"])

    def test_agents_need_the_permission_and_then_get_only_their_leads_masked(self):
        self.client.force_authenticate(self.a1)
        self.assertEqual(self.client.get(self.URL).status_code, 403)
        from accounts import rbac
        from accounts.models import RolePermission
        self.addCleanup(rbac.invalidate)
        RolePermission.objects.create(role="agent", perm="leads.export", allowed=True)
        rbac.invalidate()
        (row,) = self.rows(self.a1)
        self.assertEqual((row["Name"], row["Email"]), ("ரவி", ""))
        self.assertNotIn("9876543210", row["Phone"])


@override_settings(WHATSAPP_APP_SECRET="sec", WHATSAPP_VERIFY_TOKEN="vt", WHATSAPP_TOKEN="t", WHATSAPP_PHONE_NUMBER_ID="1")
class WhatsAppTests(APITestCase):
    def setUp(self):
        self.a1, self.a2 = mk("a1@x.com"), mk("a2@x.com")

    def hook(self, payload, sig=None):
        body = json.dumps(payload).encode()
        sig = sig or "sha256=" + hmac.new(b"sec", body, hashlib.sha256).hexdigest()
        return self.client.post("/webhooks/whatsapp/", body, content_type="application/json", headers={"X-Hub-Signature-256": sig})

    def inbound(self, text="hello", wa_id="wamid.A"):
        return {"entry": [{"changes": [{"field": "messages", "value": {
            "contacts": [{"wa_id": "919876543210", "profile": {"name": "Ravi"}}],
            "messages": [{"from": "919876543210", "id": wa_id, "type": "text", "text": {"body": text}}]}}]}]}

    def test_verify_handshake_and_signature(self):
        ok = self.client.get("/webhooks/whatsapp/?hub.mode=subscribe&hub.verify_token=vt&hub.challenge=42")
        self.assertEqual((ok.status_code, ok.content), (200, b"42"))
        self.assertEqual(self.client.get("/webhooks/whatsapp/?hub.mode=subscribe&hub.verify_token=no&hub.challenge=1").status_code, 403)
        self.assertEqual(self.hook(self.inbound(), sig="sha256=bad").status_code, 403)

    def test_unknown_number_becomes_lead_and_is_idempotent(self):
        self.assertEqual(self.hook(self.inbound()).status_code, 200)
        self.hook(self.inbound())  # Meta retry
        lead = Lead.objects.get()
        self.assertEqual((lead.name, lead.phone, lead.wa_unread), ("Ravi", "+919876543210", 1))
        self.assertEqual(WhatsAppMessage.objects.count(), 1)
        self.assertEqual(lead.source.name, "WhatsApp")

    def test_24h_window_rule_and_sender_recorded(self):
        lead = Lead.objects.create(phone="+919876543210", assigned_to=self.a1)
        self.client.force_authenticate(self.a1)
        r = self.client.post(f"/api/whatsapp/leads/{lead.id}/messages/", {"text": "Hi"}, format="json")
        self.assertEqual(r.status_code, 400)  # window closed
        Lead.objects.filter(pk=lead.pk).update(last_inbound_at=timezone.now())
        with mock.patch("whatsapp.client.requests.post") as p:
            p.return_value = mock.Mock(status_code=200, content=b"x", json=lambda: {"messages": [{"id": "wamid.9"}]})
            r = self.client.post(f"/api/whatsapp/leads/{lead.id}/messages/", {"text": "Hi Ravi"}, format="json")
        self.assertEqual(r.status_code, 201)
        m = WhatsAppMessage.objects.get()
        self.assertEqual((m.sent_by, m.state), (self.a1, "sent"))
        lead.refresh_from_db()
        self.assertIsNotNone(lead.first_contact_at)

    def test_agent_cannot_read_other_agents_chat(self):
        lead = Lead.objects.create(phone="+919876543210", assigned_to=self.a1)
        self.client.force_authenticate(self.a2)
        self.assertEqual(self.client.get(f"/api/whatsapp/leads/{lead.id}/messages/").status_code, 404)

    def test_delivery_status_updates(self):
        lead = Lead.objects.create(phone="+919876543210", assigned_to=self.a1)
        WhatsAppMessage.objects.create(lead=lead, direction="out", wa_id="wamid.S", state="sent")
        self.hook({"entry": [{"changes": [{"field": "messages", "value": {"statuses": [{"id": "wamid.S", "status": "read"}]}}]}]})
        self.assertEqual(WhatsAppMessage.objects.get().state, "read")


class ReportTests(APITestCase):
    def setUp(self):
        self.a1, self.a2, self.mgr = mk("a1@x.com"), mk("a2@x.com"), mk("m@x.com", "manager")
        IncentivePlan.objects.update_or_create(pk=1, defaults=dict(per_won=1000, per_site_visit=100, percent_of_deal=1,
                                                                 bonus_wins_threshold=2, bonus_amount=500))

    def win(self, agent, value, phone):
        lead = Lead.objects.create(phone=phone, assigned_to=agent, assigned_at=timezone.now() - timedelta(minutes=30),
                                   first_contact_at=timezone.now() - timedelta(minutes=20))
        self.client.force_authenticate(agent)
        self.client.post(f"/api/leads/{lead.id}/activities/", {"body": "visited", "status": "site_visit"}, format="json")
        self.client.post(f"/api/leads/{lead.id}/activities/", {"body": "booked", "status": "won", "deal_value": value}, format="json")

    def test_incentive_and_ranking(self):
        self.win(self.a1, "5000000", "+919000000001")
        self.win(self.a1, "3000000", "+919000000002")
        self.win(self.a2, "1000000", "+919000000003")
        self.client.force_authenticate(self.mgr)
        d = self.client.get("/api/reports/team/").json()
        top = d["agents"][0]
        self.assertEqual((top["name"], top["wins"], top["site_visits"], top["rank"]), ("a1", 2, 2, 1))
        # 2*1000 + 2*100 + 1% of 8,000,000 + bonus 500
        self.assertEqual(Decimal(str(top["incentive"])), Decimal("82700.00"))
        self.assertEqual(top["avg_response_min"], 10.0)
        self.assertEqual(d["totals"]["wins"], 3)

    def test_agent_sees_only_own_money_and_no_team_report(self):
        self.win(self.a1, "1000000", "+919000000001")
        self.client.force_authenticate(self.a2)
        self.assertEqual(self.client.get("/api/reports/team/").status_code, 403)
        self.assertEqual(self.client.get(f"/api/reports/agent/{self.a1.id}/").status_code, 403)
        board = self.client.get("/api/reports/leaderboard/").json()["results"]
        self.assertNotIn("incentive", [r for r in board if not r["me"]][0])
        self.assertIn("incentive", [r for r in board if r["me"]][0])

    def test_handling_log_and_csv_export_audited(self):
        self.win(self.a1, "1000000", "+919000000001")
        self.client.force_authenticate(self.mgr)
        row = self.client.get("/api/reports/handling/").json()["results"][0]
        self.assertEqual(row["owner"], "a1")
        self.assertEqual(row["handlers"][0]["name"], "a1")
        r = self.client.get("/api/reports/handling.csv")
        self.assertEqual(r["Content-Type"], "text/csv")
        from core.models import AuditLog
        self.assertTrue(AuditLog.objects.filter(action="report.exported").exists())
        Lead.objects.update(name="=HYPERLINK(\"http://evil\")")
        self.assertIn("'=HYPERLINK", self.client.get("/api/reports/handling.csv").content.decode())

    def test_won_then_reopened_clears_win(self):
        self.win(self.a1, "1000000", "+919000000001")
        lead = Lead.objects.get()
        self.client.force_authenticate(self.a1)
        self.client.post(f"/api/leads/{lead.id}/activities/", {"body": "cancelled", "status": "negotiation"}, format="json")
        lead.refresh_from_db()
        self.assertIsNone(lead.won_at)
        self.assertIsNone(lead.deal_value)
