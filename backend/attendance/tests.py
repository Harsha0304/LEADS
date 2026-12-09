from datetime import timedelta

from django.utils import timezone
from rest_framework.test import APITestCase

from accounts.models import User
from attendance.models import LocationPing, WorkSession
from core.models import AuditLog


def mk(email, role="agent"):
    return User.objects.create_user(email=email, password="x" * 14, name=email.split("@")[0], role=role)


class AttendanceTests(APITestCase):
    def setUp(self):
        self.a, self.mgr, self.adm = mk("a@x.com"), mk("m@x.com", "manager"), mk("ad@x.com", "admin")

    def test_login_opens_session_and_logout_closes_it(self):
        r = self.client.post("/api/auth/login/", {"email": "a@x.com", "password": "x" * 14}, format="json")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(WorkSession.objects.filter(user=self.a, logout_at=None).count(), 1)
        self.client.force_authenticate(self.a)
        self.client.post("/api/attendance/heartbeat/")
        self.assertEqual(WorkSession.objects.filter(user=self.a).count(), 1)  # joined, not duplicated
        self.client.post("/api/attendance/clock-out/")
        s = WorkSession.objects.get()
        self.assertEqual(s.end_reason, "logout")

    def test_stale_session_ends_at_last_seen(self):
        old = timezone.now() - timedelta(hours=3)
        s = WorkSession.objects.create(user=self.a, login_at=old - timedelta(hours=2), last_seen=old)
        self.client.force_authenticate(self.a)
        self.client.post("/api/attendance/heartbeat/")
        s.refresh_from_db()
        self.assertEqual((s.end_reason, s.logout_at), ("timeout", old))
        self.assertEqual(s.seconds, 7200)  # does not count the time the browser was closed
        self.assertEqual(WorkSession.objects.count(), 2)

    def test_location_requires_admin_enabling_and_is_audited(self):
        self.client.force_authenticate(self.a)
        self.assertEqual(self.client.post("/api/attendance/location/", {"lat": 13.08, "lng": 80.27}, format="json").status_code, 403)
        self.client.force_authenticate(self.adm)
        self.client.patch(f"/api/auth/users/{self.a.id}/", {"track_location": True}, format="json")
        self.a.refresh_from_db()
        self.client.force_authenticate(self.a)
        self.assertTrue(self.client.get("/api/attendance/me/").json()["track_location"])
        self.assertEqual(self.client.post("/api/attendance/location/", {"lat": 13.08, "lng": 80.27, "accuracy": 20}, format="json").status_code, 200)
        self.assertEqual(self.client.post("/api/attendance/location/", {"lat": 999, "lng": 0}, format="json").status_code, 400)
        self.assertEqual(LocationPing.objects.count(), 1)
        self.client.force_authenticate(self.adm)
        pts = self.client.get(f"/api/attendance/trail/{self.a.id}/").json()["points"]
        self.assertEqual(len(pts), 1)
        self.assertTrue(AuditLog.objects.filter(action="attendance.trail_viewed").exists())

    def test_managers_see_hours_but_never_locations(self):
        self.adm.track_location = False
        self.a.track_location = True
        self.a.save()
        LocationPing.objects.create(user=self.a, lat=13.0, lng=80.0)
        WorkSession.objects.create(user=self.a, login_at=timezone.now() - timedelta(hours=2), last_seen=timezone.now())
        self.client.force_authenticate(self.mgr)
        live = self.client.get("/api/attendance/live/").json()["results"]
        row = [r for r in live if r["name"] == "a"][0]
        self.assertTrue(row["online"])
        self.assertNotIn("location", row)
        self.assertEqual(self.client.get(f"/api/attendance/trail/{self.a.id}/").status_code, 403)
        rep = self.client.get("/api/attendance/report/").json()["results"]
        self.assertTrue([r for r in rep if r["name"] == "a"][0]["total_seconds"] >= 7000)
        self.client.force_authenticate(self.adm)
        row = [r for r in self.client.get("/api/attendance/live/").json()["results"] if r["name"] == "a"][0]
        self.assertEqual(row["location"]["lat"], 13.0)

    def test_agents_cannot_view_reports(self):
        self.client.force_authenticate(self.a)
        self.assertEqual(self.client.get("/api/attendance/report/").status_code, 403)
        self.assertEqual(self.client.get("/api/attendance/live/").status_code, 403)
