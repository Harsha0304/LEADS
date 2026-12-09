from datetime import datetime, time, timedelta
from decimal import Decimal, InvalidOperation

from django.utils import timezone
from rest_framework.decorators import api_view, permission_classes, throttle_classes
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.throttling import UserRateThrottle

from accounts.models import User
from accounts.permissions import Perm
from core import audit

from . import services as svc
from .models import LocationPing, WorkSession


class PingThrottle(UserRateThrottle):
    scope = "ping"


def _state(user, s=None):
    return {"track_location": user.track_location, "worked_today": svc.seconds_today(user),
            "login_at": s.login_at if s else None}


@api_view(["POST"])
@throttle_classes([PingThrottle])
def heartbeat(request):
    return Response(_state(request.user, svc.heartbeat(request.user, request)))


@api_view(["POST"])
def clock_out(request):
    svc.clock_out(request.user)
    return Response({"ok": True})


@api_view(["GET"])
def me(request):
    return Response(_state(request.user))


@api_view(["POST"])
@throttle_classes([PingThrottle])
def location(request):
    u = request.user
    if not u.track_location:
        raise PermissionDenied("Location sharing is not enabled for your account")
    try:
        lat, lng = Decimal(str(request.data.get("lat"))).quantize(Decimal("0.000001")), Decimal(str(request.data.get("lng"))).quantize(Decimal("0.000001"))
    except (InvalidOperation, TypeError):
        raise ValidationError("Invalid coordinates")
    if not (-90 <= lat <= 90 and -180 <= lng <= 180):
        raise ValidationError("Invalid coordinates")
    last = LocationPing.objects.filter(user=u).first()
    if last and (timezone.now() - last.at).total_seconds() < 45:
        return Response({"ok": True, "skipped": True})
    acc = request.data.get("accuracy")
    LocationPing.objects.create(user=u, session=WorkSession.objects.filter(user=u, logout_at__isnull=True).first(), lat=lat, lng=lng,
                                accuracy=float(acc) if isinstance(acc, (int, float)) else None)
    return Response({"ok": True})


def _range(request, days=7):
    today = timezone.localdate()
    try:
        end = datetime.strptime(request.query_params.get("to", ""), "%Y-%m-%d").date()
    except ValueError:
        end = today
    try:
        start = datetime.strptime(request.query_params.get("from", ""), "%Y-%m-%d").date()
    except ValueError:
        start = end - timedelta(days=days - 1)
    start = max(start, end - timedelta(days=92))
    tz = timezone.get_current_timezone()
    return start, end, timezone.make_aware(datetime.combine(start, time.min), tz), timezone.make_aware(datetime.combine(end + timedelta(days=1), time.min), tz)


@api_view(["GET"])
@permission_classes([Perm("attendance.view")])
def live(request):
    """Who is online right now, and (admin only, tracked users only) where they last were."""
    now = timezone.now()
    admin = request.user.can("location.view")
    rows = []
    for u in User.objects.filter(is_active=True).exclude(role="admin").order_by("name"):
        s = WorkSession.objects.filter(user=u, logout_at__isnull=True, last_seen__gte=now - svc.STALE).first()
        last_s = s or WorkSession.objects.filter(user=u).first()
        row = {"id": u.id, "name": u.name, "role": u.role, "online": bool(s), "since": s.login_at if s else None,
               "last_seen": last_s.end if last_s else None, "worked_today": svc.seconds_today(u), "track_location": u.track_location}
        if admin and u.track_location:
            p = LocationPing.objects.filter(user=u).first()
            row["location"] = {"lat": float(p.lat), "lng": float(p.lng), "accuracy": p.accuracy, "at": p.at} if p else None
        rows.append(row)
    return Response({"results": rows, "online": sum(r["online"] for r in rows)})


@api_view(["GET"])
@permission_classes([Perm("attendance.view")])
def report(request):
    """Per person, per day: first login, last logout, and time worked."""
    d0, d1, t0, t1 = _range(request)
    users = User.objects.filter(is_active=True).exclude(role="admin").order_by("name")
    if request.query_params.get("user"):
        users = users.filter(pk=request.query_params["user"])
    sess = {}
    for s in WorkSession.objects.filter(user__in=users, login_at__gte=t0, login_at__lt=t1).order_by("login_at"):
        sess.setdefault(s.user_id, []).append(s)
    out = []
    for u in users:
        days = {}
        for s in sess.get(u.id, []):
            d = timezone.localtime(s.login_at).date().isoformat()
            r = days.setdefault(d, {"date": d, "first_in": s.login_at, "last_out": s.end, "seconds": 0, "sessions": 0})
            r["last_out"] = max(r["last_out"], s.end)
            r["seconds"] += s.seconds
            r["sessions"] += 1
        rows = sorted(days.values(), key=lambda r: r["date"], reverse=True)
        total = sum(r["seconds"] for r in rows)
        out.append({"id": u.id, "name": u.name, "role": u.role, "days_present": len(rows), "total_seconds": total,
                    "avg_seconds": total // len(rows) if rows else 0, "days": rows})
    audit.log(request, "attendance.report_viewed", None, frm=str(d0), to=str(d1))
    return Response({"from": d0, "to": d1, "results": out})


@api_view(["GET"])
@permission_classes([Perm("location.view")])
def trail(request, pk):
    """Location history for one tracked person on one day. Admin only; every view is audited."""
    try:
        u = User.objects.get(pk=pk)
    except User.DoesNotExist:
        return Response(status=404)
    try:
        day = datetime.strptime(request.query_params.get("date", ""), "%Y-%m-%d").date()
    except ValueError:
        day = timezone.localdate()
    tz = timezone.get_current_timezone()
    a = timezone.make_aware(datetime.combine(day, time.min), tz)
    pings = LocationPing.objects.filter(user=u, at__gte=a, at__lt=a + timedelta(days=1)).order_by("at")
    audit.log(request, "attendance.trail_viewed", u, date=str(day))
    return Response({"user": {"id": u.id, "name": u.name, "track_location": u.track_location}, "date": day,
                     "points": [{"lat": float(p.lat), "lng": float(p.lng), "accuracy": p.accuracy, "at": p.at} for p in pings]})
