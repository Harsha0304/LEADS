from datetime import timedelta

from django.utils import timezone

from core.audit import client_ip

from .models import WorkSession

STALE = timedelta(minutes=3)  # browser sends a heartbeat every minute; 3 missed = gone


def close_stale(user, now=None):
    now = now or timezone.now()
    for s in WorkSession.objects.filter(user=user, logout_at__isnull=True, last_seen__lt=now - STALE):
        s.logout_at, s.end_reason = s.last_seen, "timeout"
        s.save(update_fields=["logout_at", "end_reason"])


def start_session(user, request=None):
    now = timezone.now()
    close_stale(user, now)
    open_ = WorkSession.objects.filter(user=user, logout_at__isnull=True).first()
    if open_:
        return open_
    return WorkSession.objects.create(
        user=user, login_at=now, last_seen=now, ip=client_ip(request) if request else None,
        device=(request.headers.get("User-Agent", "")[:200] if request else ""))


def heartbeat(user, request=None):
    s = start_session(user, request)
    s.last_seen = timezone.now()
    s.save(update_fields=["last_seen"])
    return s


def clock_out(user):
    now = timezone.now()
    WorkSession.objects.filter(user=user, logout_at__isnull=True).update(logout_at=now, last_seen=now, end_reason="logout")


def seconds_today(user, now=None):
    now = now or timezone.now()
    start = now.astimezone().replace(hour=0, minute=0, second=0, microsecond=0)
    total = 0
    for s in WorkSession.objects.filter(user=user, last_seen__gte=start):
        a = max(s.login_at, start)
        total += max(0, int(((s.logout_at or s.last_seen) - a).total_seconds()))
    return total
