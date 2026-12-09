from datetime import date, datetime, time, timedelta
from decimal import Decimal

from django.db.models import Avg, Count, DurationField, ExpressionWrapper, F, Q, Sum
from django.db.models.functions import Coalesce, TruncDate
from django.utils import timezone

from accounts.models import User
from automation.models import IncentivePlan, Notification
from leads.models import Activity, FollowUp, Lead
from recordings.models import Recording
from whatsapp.models import WhatsAppMessage

TOUCH_EXCLUDE = ("assign", "system")


def parse_range(request, default_days=30):
    today = timezone.localdate()

    def d(name, fallback):
        try:
            return date.fromisoformat(request.query_params.get(name, ""))
        except ValueError:
            return fallback

    end = d("to", today)
    start = d("from", end - timedelta(days=default_days - 1))
    if start > end:
        start, end = end, start
    if (end - start).days > 366:
        start = end - timedelta(days=366)
    tz = timezone.get_current_timezone()
    return start, end, timezone.make_aware(datetime.combine(start, time.min), tz), timezone.make_aware(datetime.combine(end + timedelta(days=1), time.min), tz)


def incentive_for(plan: IncentivePlan, wins: int, site_visits: int, revenue: Decimal) -> Decimal:
    amt = plan.per_won * wins + plan.per_site_visit * site_visits + (revenue * plan.percent_of_deal / 100)
    if plan.bonus_wins_threshold and wins >= plan.bonus_wins_threshold:
        amt += plan.bonus_amount
    return amt.quantize(Decimal("0.01"))


def agent_metrics(agent: User, t0, t1, plan: IncentivePlan | None = None) -> dict:
    plan = plan or IncentivePlan.get()
    assigned_qs = Lead.objects.filter(assigned_to=agent).annotate(at=Coalesce("assigned_at", "created_at")).filter(at__gte=t0, at__lt=t1)
    assigned = assigned_qs.count()
    acts = Activity.objects.filter(user=agent, created_at__gte=t0, created_at__lt=t1)
    handled = acts.exclude(kind__in=TOUCH_EXCLUDE).values("lead").distinct().count()
    calls = acts.filter(kind="call").count()
    wa_sent = WhatsAppMessage.objects.filter(sent_by=agent, direction="out", created_at__gte=t0, created_at__lt=t1).count()
    recs = Recording.objects.filter(agent=agent, status="uploaded", started_at__gte=t0, started_at__lt=t1).count()
    site_visits = acts.filter(status_after="site_visit").values("lead").distinct().count()
    won_qs = Lead.objects.filter(assigned_to=agent, status="won", won_at__gte=t0, won_at__lt=t1)
    wins = won_qs.count()
    revenue = won_qs.aggregate(s=Sum("deal_value"))["s"] or Decimal(0)
    resp = (assigned_qs.filter(first_contact_at__isnull=False)
            .annotate(d=ExpressionWrapper(F("first_contact_at") - F("at"), output_field=DurationField())).aggregate(a=Avg("d"))["a"])
    return {
        "id": agent.id, "name": agent.name, "active": agent.is_active,
        "assigned": assigned, "handled": handled, "calls": calls, "whatsapp_sent": wa_sent, "recordings": recs,
        "site_visits": site_visits, "wins": wins, "revenue": float(revenue),
        "win_rate": round(100 * wins / assigned, 1) if assigned else 0.0,
        "avg_response_min": round(resp.total_seconds() / 60, 1) if resp else None,
        "sla_breaches": Notification.objects.filter(user=agent, kind="sla", created_at__gte=t0, created_at__lt=t1).count(),
        "open_leads": Lead.objects.filter(assigned_to=agent).exclude(status__in=Lead.CLOSED).count(),
        "overdue_followups": FollowUp.objects.filter(agent=agent, done=False, due_at__lt=timezone.now()).count(),
        "incentive": float(incentive_for(plan, wins, site_visits, revenue)),
    }


def team_metrics(t0, t1):
    plan = IncentivePlan.get()
    rows = [agent_metrics(a, t0, t1, plan) for a in User.objects.filter(role=User.Role.AGENT).order_by("name")]
    rows = [r for r in rows if r["active"] or r["assigned"] or r["handled"] or r["wins"]]
    rows.sort(key=lambda r: (-r["wins"], -r["site_visits"], -r["revenue"], r["name"]))
    for i, r in enumerate(rows, 1):
        r["rank"] = i
    return rows


def daily_series(t0, t1, user=None):
    """Leads received vs won per day for the range."""
    lead_q = Lead.objects.filter(created_at__gte=t0, created_at__lt=t1)
    won_q = Lead.objects.filter(won_at__gte=t0, won_at__lt=t1)
    if user:
        lead_q, won_q = lead_q.filter(assigned_to=user), won_q.filter(assigned_to=user)
    a = {r["d"]: r["n"] for r in lead_q.annotate(d=TruncDate("created_at")).values("d").annotate(n=Count("id"))}
    b = {r["d"]: r["n"] for r in won_q.annotate(d=TruncDate("won_at")).values("d").annotate(n=Count("id"))}
    out, d = [], t0.date()
    while d < t1.date():
        out.append({"date": d.isoformat(), "leads": a.get(d, 0), "won": b.get(d, 0)})
        d += timedelta(days=1)
    return out


def handled_leads(agent: User, t0, t1, limit=150):
    """Every lead the agent touched in the range, with what they did on it."""
    rows = (Activity.objects.filter(user=agent, created_at__gte=t0, created_at__lt=t1).exclude(kind__in=TOUCH_EXCLUDE)
            .values("lead").annotate(actions=Count("id"), calls=Count("id", filter=Q(kind="call")),
                                     whatsapp=Count("id", filter=Q(kind="whatsapp")))
            .order_by("-actions")[:limit])
    stats = {r["lead"]: r for r in rows}
    leads = Lead.objects.filter(pk__in=stats).select_related("assigned_to", "source")
    out = []
    for l in leads:
        s = stats[l.pk]
        base = l.assigned_at or l.created_at
        out.append({"lead": l.id, "name": l.name, "phone": l.phone, "status": l.status, "source": l.source.name if l.source else None,
                    "owner": l.assigned_to.name if l.assigned_to else None, "is_owner": l.assigned_to_id == agent.id,
                    "actions": s["actions"], "calls": s["calls"], "whatsapp": s["whatsapp"], "won_at": l.won_at, "deal_value": float(l.deal_value or 0),
                    "response_min": round((l.first_contact_at - base).total_seconds() / 60, 1) if l.first_contact_at and l.assigned_to_id == agent.id else None})
    out.sort(key=lambda r: -r["actions"])
    return out
