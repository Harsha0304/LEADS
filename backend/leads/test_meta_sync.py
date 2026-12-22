"""Meta Lead Ads: field mapping, the lead pull (history + catch-up), the hardened webhook and the admin endpoints.
Meta's Graph API is faked; nothing here talks to Meta."""
import hashlib
import hmac
import json
from datetime import timedelta
from unittest import mock

from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from accounts.models import User
from automation.models import AutomationSettings, Notification
from leads import meta_sync
from leads.models import Activity, ExternalRef, Lead, MetaSync

TOKEN = "PAGE-TOKEN-SECRET"


def mk(email, role="agent"):
    return User.objects.create_user(email=email, password="x" * 14, name=email.split("@")[0], role=role)


def ago(**kw):
    return (timezone.now() - timedelta(**kw)).strftime("%Y-%m-%dT%H:%M:%S+0000")


def meta_lead(i, phone, created, name="Lead", extra=()):
    fields = [{"name": "full_name", "values": [f"{name} {i}"]}, {"name": "phone_number", "values": [phone]}, *extra]
    return {"id": str(i), "created_time": created, "field_data": fields, "campaign_name": "Green Meadows"}


class FakeGraph:
    """Answers the Graph calls the pull makes. leads_by_form: form id -> list of pages (each a list of leads)."""

    def __init__(self, leads_by_form, fail_on=None):
        self.leads_by_form, self.fail_on, self.calls = leads_by_form, fail_on, []

    def resp(self, code, body):
        return mock.Mock(status_code=code, **{"json.return_value": body})

    def get(self, url, params=None, timeout=None):
        path = url.split("/v21.0/", 1)[1]
        self.calls.append((path, dict(params or {})))
        assert params["access_token"] == TOKEN
        if self.fail_on and self.fail_on in path:
            return self.resp(400, {"error": {"message": "(#200) Requires leads_retrieval permission"}})
        if path == "me":
            return self.resp(200, {"id": "PAGE1", "name": "CS Promoters"})
        if path == "PAGE1/leadgen_forms":
            return self.resp(200, {"data": [{"id": f, "name": f"Form {f}"} for f in self.leads_by_form]})
        if path == "PAGE1/subscribed_apps":
            return self.resp(200, {"data": [{"name": "app", "subscribed_fields": ["leadgen"]}]})
        form = path.split("/")[0]
        pages = self.leads_by_form[form]
        n = int(params.get("after") or 0)
        body = {"data": pages[n] if pages else []}
        if n + 1 < len(pages):
            body["paging"] = {"cursors": {"after": str(n + 1)}, "next": f"https://graph.facebook.com/next?access_token={TOKEN}"}
        return self.resp(200, body)


@override_settings(META_PAGE_ACCESS_TOKEN=TOKEN, META_API_VERSION="v21.0")
class Base(APITestCase):
    def setUp(self):
        self.a1, self.a2 = mk("a1@x.com"), mk("a2@x.com")
        self.mgr, self.admin = mk("m@x.com", "manager"), mk("ad@x.com", "admin")
        cfg = AutomationSettings.get()
        cfg.assignment_mode = "claim"
        cfg.save()

    def run_sync(self, graph, **kw):
        with mock.patch("leads.meta_sync.requests.get", side_effect=graph.get), \
                mock.patch("automation.engine.on_new_lead") as alerts:
            stats = meta_sync.sync(**kw)
        return stats, alerts


class MappingTests(APITestCase):
    def test_standard_custom_and_split_name(self):
        out = meta_sync.map_lead({"field_data": [
            {"name": "first_name", "values": ["Ravi"]}, {"name": "last_name", "values": ["Kumar"]},
            {"name": "phone_number", "values": ["+919000000001"]},
            {"name": "what_is_your_budget?", "values": ["40-50L"]},
            {"name": "preferred_location", "values": ["Hosur", "Bagalur"]},
            {"name": "when_do_you_plan_to_buy?", "values": ["3 months"]}]}, form_name="Diwali form")
        self.assertEqual((out["name"], out["phone"], out["budget"], out["campaign"]),
                         ("Ravi Kumar", "+919000000001", "40-50L", "Diwali form"))
        self.assertIn("Preferred location: Hosur, Bagalur", out["message"])
        self.assertIn("When do you plan to buy: 3 months", out["message"])
        self.assertNotIn("budget", out["message"].lower())


class PullTests(Base):
    def test_full_history_pull_pages_forms_and_alerts_only_fresh_leads(self):
        graph = FakeGraph({
            "F1": [[meta_lead(1, "9000000001", ago(days=30)), meta_lead(2, "9000000002", ago(days=20))],
                   [meta_lead(3, "9000000003", ago(minutes=5))]],
            "F2": [[meta_lead(4, "9000000004", ago(days=3)), {"id": "5", "created_time": ago(days=2), "field_data": [
                {"name": "full_name", "values": ["No Phone"]}]}]],
        })
        stats, alerts = self.run_sync(graph, full=True)
        self.assertEqual((stats["created"], stats["skipped"], stats["forms"], stats["done"]), (4, 1, 2, True))
        self.assertEqual(set(Lead.objects.values_list("external_id", flat=True)), {"meta:1", "meta:2", "meta:3", "meta:4"})
        self.assertEqual(alerts.call_count, 1)  # only the 5-minute-old lead gets the normal new-lead alert
        self.assertEqual(Lead.objects.get(external_id="meta:1").campaign, "Green Meadows")
        self.assertTrue(Notification.objects.filter(user=self.a1, title__startswith="3 earlier Meta leads").exists())
        self.assertTrue(Notification.objects.filter(user=self.mgr, kind="system").exists())
        state = MetaSync.get()
        self.assertIsNotNone(state.covered_until)
        self.assertEqual(state.resume, {})
        self.assertTrue(all("filtering" not in p for path, p in graph.calls if path.endswith("/leads")))

    def test_rerun_adds_nothing_twice_even_for_repeat_enquiries(self):
        first = Lead.objects.create(name="Walk-in", phone="+919000000009")
        graph = FakeGraph({"F1": [[meta_lead(1, "9000000001", ago(days=1)), meta_lead(9, "9000000009", ago(days=1))]]})
        self.run_sync(graph, full=True)
        self.assertEqual(ExternalRef.objects.get().lead, first)
        repeats = Activity.objects.filter(lead=first, body__startswith="Repeat enquiry").count()
        stats, _ = self.run_sync(graph, full=True)
        self.assertEqual((stats["created"], stats["existing"]), (0, 2))
        self.assertEqual(Lead.objects.count(), 2)
        self.assertEqual(Activity.objects.filter(lead=first, body__startswith="Repeat enquiry").count(), repeats)

    def test_incremental_pull_asks_only_for_recent_leads(self):
        covered = timezone.now() - timedelta(hours=3)
        MetaSync.objects.create(pk=1, covered_until=covered)
        graph = FakeGraph({"F1": [[]]})
        self.run_sync(graph)
        params = next(p for path, p in graph.calls if path == "F1/leads")
        flt = json.loads(params["filtering"])[0]
        self.assertEqual((flt["field"], flt["operator"]), ("time_created", "GREATER_THAN"))
        self.assertEqual(flt["value"], int((covered - meta_sync.OVERLAP).timestamp()))

    def test_time_budget_saves_progress_without_the_token_and_resumes(self):
        graph = FakeGraph({"F1": [[meta_lead(1, "9000000001", ago(days=9))], [meta_lead(2, "9000000002", ago(days=8))]],
                           "F2": [[meta_lead(3, "9000000003", ago(days=7))]]})
        stats, _ = self.run_sync(graph, full=True, budget=0)
        self.assertFalse(stats["done"])
        state = MetaSync.get()
        self.assertTrue(state.resume)
        self.assertNotIn(TOKEN, json.dumps(state.resume))
        self.assertIsNone(state.covered_until)
        for _ in range(5):
            stats, _ = self.run_sync(graph, budget=0)
            if stats["done"]:
                break
        self.assertTrue(stats["done"])
        self.assertEqual(Lead.objects.count(), 3)
        self.assertIsNotNone(MetaSync.get().covered_until)

    def test_meta_error_is_saved_and_raised(self):
        graph = FakeGraph({"F1": [[]]}, fail_on="F1/leads")
        with self.assertRaises(meta_sync.MetaError):
            self.run_sync(graph, full=True)
        state = MetaSync.get()
        self.assertIn("leads_retrieval", state.last_error)
        self.assertIsNone(state.locked_until)
        self.assertNotIn(TOKEN, state.last_error)

    def test_only_one_pull_at_a_time(self):
        MetaSync.objects.create(pk=1, locked_until=timezone.now() + timedelta(minutes=1))
        self.assertEqual(self.run_sync(FakeGraph({}))[0], {"busy": True})

    def test_automatic_pull_runs_on_its_interval(self):
        graph = FakeGraph({"F1": [[meta_lead(1, "9000000001", ago(days=1))]]})
        with mock.patch("leads.meta_sync.requests.get", side_effect=graph.get):
            self.assertEqual(meta_sync.maybe_sync()["created"], 1)
            self.assertIsNone(meta_sync.maybe_sync())  # ran moments ago
            MetaSync.objects.filter(pk=1).update(last_run_at=timezone.now() - timedelta(minutes=20))
            self.assertEqual(meta_sync.maybe_sync()["created"], 0)

    @override_settings(META_PAGE_ACCESS_TOKEN="")
    def test_nothing_happens_without_a_token(self):
        self.assertIsNone(meta_sync.maybe_sync())


@override_settings(META_APP_SECRET="s3cret", META_PAGE_ACCESS_TOKEN=TOKEN, META_API_VERSION="v21.0")
class WebhookTests(Base):
    def post(self, ids):
        body = json.dumps({"entry": [{"changes": [{"field": "leadgen", "value": {"leadgen_id": i}} for i in ids]}]}).encode()
        sig = "sha256=" + hmac.new(b"s3cret", body, hashlib.sha256).hexdigest()
        return self.client.post("/webhooks/meta/", body, content_type="application/json", headers={"X-Hub-Signature-256": sig})

    def fake(self, leads, down=()):
        def get(url, params=None, timeout=None):
            lid = url.rsplit("/", 1)[1]
            if lid in down:
                return mock.Mock(status_code=500, **{"json.return_value": {}})
            return mock.Mock(status_code=200, **{"json.return_value": leads[lid]})
        return mock.patch("leads.meta_sync.requests.get", side_effect=get)

    def test_lead_without_phone_does_not_block_the_others(self):
        leads = {"1": {"id": "1", "field_data": [{"name": "full_name", "values": ["No phone"]}]},
                 "2": meta_lead(2, "9000000002", ago(minutes=1), extra=[{"name": "site_visit_day", "values": ["Sunday"]}])}
        with self.fake(leads):
            r = self.post(["1", "2"])
        self.assertEqual(r.status_code, 200)  # no endless Meta retries for a lead that can never be saved
        lead = Lead.objects.get()
        self.assertEqual(lead.external_id, "meta:2")
        self.assertIn("Site visit day: Sunday", lead.message)

    def test_meta_outage_retries_without_duplicates(self):
        leads = {"1": meta_lead(1, "9000000001", ago(minutes=1)), "2": meta_lead(2, "9000000002", ago(minutes=1))}
        with self.fake(leads, down={"2"}):
            self.assertEqual(self.post(["1", "2"]).status_code, 502)
        self.assertEqual(Lead.objects.count(), 1)
        with self.fake(leads):  # Meta delivers the same batch again
            self.assertEqual(self.post(["1", "2"]).status_code, 200)
        self.assertEqual(Lead.objects.count(), 2)


@override_settings(META_PAGE_ACCESS_TOKEN=TOKEN, META_API_VERSION="v21.0")
class EndpointTests(Base):
    URL = "/api/admin/integrations/meta/sync/"

    def test_admin_can_pull_and_see_state_others_cannot(self):
        graph = FakeGraph({"F1": [[meta_lead(1, "9000000001", ago(days=1))]]})
        for u in (self.a1, self.mgr):
            self.client.force_authenticate(u)
            self.assertEqual(self.client.post(self.URL, {"full": True}, format="json").status_code, 403)
        self.client.force_authenticate(self.admin)
        with mock.patch("leads.meta_sync.requests.get", side_effect=graph.get):
            r = self.client.post(self.URL, {"full": True}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()["state"]["stats"]["created"], 1)
        self.assertFalse(r.json()["state"]["pending"])
        self.assertEqual(self.client.get(self.URL).json()["stats"]["created"], 1)

    def test_error_comes_back_as_a_readable_message(self):
        self.client.force_authenticate(self.admin)
        graph = FakeGraph({"F1": [[]]}, fail_on="leadgen_forms")
        with mock.patch("leads.meta_sync.requests.get", side_effect=graph.get):
            r = self.client.post(self.URL, {}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("leads_retrieval", r.json()["detail"])

    def test_subscribe_and_test_connection(self):
        self.client.force_authenticate(self.admin)
        graph = FakeGraph({"F1": [[]]})
        post = mock.Mock(status_code=200, **{"json.return_value": {"success": True}})
        with mock.patch("leads.meta_sync.requests.get", side_effect=graph.get), \
                mock.patch("leads.meta_sync.requests.post", return_value=post) as p:
            r = self.client.post("/api/admin/integrations/meta/subscribe/")
            t = self.client.post("/api/admin/integrations/test/", {"group": "meta"}, format="json")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(p.call_args.kwargs["data"]["subscribed_fields"], "leadgen")
        self.assertTrue(p.call_args.args[0].endswith("/PAGE1/subscribed_apps"))
        self.assertTrue(t.json()["ok"], t.json())
        self.assertIn("1 lead form found", t.json()["message"])
        self.assertIn("Page is subscribed", t.json()["message"])
