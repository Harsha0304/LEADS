import csv

from django.db.models import Count, Q, Sum
from django.http import HttpResponse
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from accounts.models import User
from accounts.permissions import Perm
from core import audit
from leads.models import Activity, Lead
from leads.privacy import policy

from . import metrics as m


def _safe(v):
    """Neutralise spreadsheet formula injection in exported text."""
    s = "" if v is None else str(v)
    return "'" + s if s[:1] in ("=", "+", "-", "@") else s


@api_view(["GET"])
@permission_classes([Perm("reports.view")])
def team(request):
    d0, d1, t0, t1 = m.parse_range(request)
    rows = m.team_metrics(t0, t1)
    tot = {k: sum(r[k] for r in rows) for k in ("assigned", "handled", "calls", "whatsapp_sent", "site_visits", "wins", "revenue", "incentive", "sla_breaches")}
    tot["win_rate"] = round(100 * tot["wins"] / tot["assigned"], 1) if tot["assigned"] else 0
    return Response({"from": d0, "to": d1, "agents": rows, "totals": tot, "daily": m.daily_series(t0, t1)})


@api_view(["GET"])
def agent_detail(request, pk):
    u = request.user
    if not u.can("reports.view") and u.id != int(pk):
        return Response(status=403)
    try:
        agent = User.objects.get(pk=pk, role=User.Role.AGENT)
    except User.DoesNotExist:
        return Response(status=404)
    d0, d1, t0, t1 = m.parse_range(request)
    pol = policy(request)
    leads = m.handled_leads(agent, t0, t1)
    for l in leads:
        l["phone"] = pol.phone(l["phone"])
    team_rows = m.team_metrics(t0, t1)
    mine = next((r for r in team_rows if r["id"] == agent.id), m.agent_metrics(agent, t0, t1))
    return Response({"from": d0, "to": d1, "agent": mine, "team_size": len(team_rows), "leads": leads, "daily": m.daily_series(t0, t1, agent)})


@api_view(["GET"])
@permission_classes([Perm("leaderboard.view")])
def leaderboard(request):
    """Open to every agent: ranking motivates; money figures are shown only for yourself (or to managers)."""
    d0, d1, t0, t1 = m.parse_range(request, default_days=30)
    rows = m.team_metrics(t0, t1)
    mgr = request.user.can("reports.view")
    out = []
    for r in rows:
        own = r["id"] == request.user.id
        item = {k: r[k] for k in ("rank", "id", "name", "wins", "site_visits", "assigned", "win_rate", "avg_response_min")}
        if mgr or own:
            item.update(revenue=r["revenue"], incentive=r["incentive"])
        item["me"] = own
        out.append(item)
    return Response({"from": d0, "to": d1, "results": out})


@api_view(["GET"])
@permission_classes([Perm("reports.view")])
def handling(request):
    """Customer handling log: for every lead, who owned it, who touched it, how fast, what happened."""
    d0, d1, t0, t1 = m.parse_range(request, default_days=30)
    qs = Lead.objects.filter(created_at__gte=t0, created_at__lt=t1).select_related("assigned_to", "source")
    if request.query_params.get("agent"):
        qs = qs.filter(Q(assigned_to=request.query_params["agent"]) | Q(activities__user=request.query_params["agent"])).distinct()
    if request.query_params.get("status"):
        qs = qs.filter(status=request.query_params["status"])
    q = request.query_params.get("search")
    if q:
        qs = qs.filter(Q(name__icontains=q) | Q(phone__icontains=q) | Q(campaign__icontains=q))
    count = qs.count()
    try:
        page, size = max(1, int(request.query_params.get("page", 1))), min(100, int(request.query_params.get("page_size", 20)))
    except ValueError:
        page, size = 1, 20
    leads = list(qs.order_by("-created_at")[(page - 1) * size: page * size])
    ids = [l.id for l in leads]
    by_lead = {}
    for r in (Activity.objects.filter(lead__in=ids, user__isnull=False).exclude(kind="assign")
              .values("lead", "user__name").annotate(n=Count("id"))):
        by_lead.setdefault(r["lead"], []).append({"name": r["user__name"], "actions": r["n"]})
    out = []
    for l in leads:
        base = l.assigned_at or l.created_at
        out.append({"lead": l.id, "name": l.name or l.phone, "phone": l.phone, "status": l.status, "source": l.source.name if l.source else None,
                    "campaign": l.campaign, "owner": l.assigned_to.name if l.assigned_to else None, "received": l.created_at,
                    "response_min": round((l.first_contact_at - base).total_seconds() / 60, 1) if l.first_contact_at else None,
                    "handlers": sorted(by_lead.get(l.id, []), key=lambda h: -h["actions"]), "deal_value": float(l.deal_value or 0)})
    return Response({"count": count, "results": out})


@api_view(["GET"])
@permission_classes([Perm("reports.view")])
def sources(request):
    d0, d1, t0, t1 = m.parse_range(request)
    qs = Lead.objects.filter(created_at__gte=t0, created_at__lt=t1)

    def agg(keys):
        rows = qs.values(*keys).annotate(leads=Count("id"), contacted=Count("id", filter=Q(first_contact_at__isnull=False)),
                                         visits=Count("id", filter=Q(status__in=["site_visit", "negotiation", "won"])),
                                         won=Count("id", filter=Q(status="won")), revenue=Sum("deal_value", filter=Q(status="won"))).order_by("-leads")
        return [{"source": r.get("source__name") or "Unknown", "campaign": r.get("campaign") or "—", "leads": r["leads"], "contacted": r["contacted"],
                 "visits": r["visits"], "won": r["won"], "revenue": float(r["revenue"] or 0),
                 "win_rate": round(100 * r["won"] / r["leads"], 1) if r["leads"] else 0} for r in rows]
    return Response({"from": d0, "to": d1, "sources": agg(["source__name"]), "campaigns": agg(["source__name", "campaign"])[:50]})


def _csv(name, header, rows):
    resp = HttpResponse(content_type="text/csv")
    resp["Content-Disposition"] = f'attachment; filename="{name}"'
    w = csv.writer(resp)
    w.writerow(header)
    for r in rows:
        w.writerow([_safe(c) for c in r])
    return resp


@api_view(["GET"])
@permission_classes([Perm("reports.view", "reports.export")])
def export_team(request):
    d0, d1, t0, t1 = m.parse_range(request)
    audit.log(request, "report.exported", None, report="team", frm=str(d0), to=str(d1))
    rows = m.team_metrics(t0, t1)
    return _csv(f"team-report-{d0}-{d1}.csv",
                ["Rank", "Agent", "Leads assigned", "Leads handled", "Calls", "WhatsApp sent", "Site visits", "Won", "Win rate %", "Revenue", "Avg first response (min)", "SLA breaches", "Incentive"],
                [[r["rank"], r["name"], r["assigned"], r["handled"], r["calls"], r["whatsapp_sent"], r["site_visits"], r["wins"], r["win_rate"], r["revenue"], r["avg_response_min"], r["sla_breaches"], r["incentive"]] for r in rows])


@api_view(["GET"])
@permission_classes([Perm("reports.view", "reports.export")])
def export_handling(request):
    d0, d1, t0, t1 = m.parse_range(request)
    audit.log(request, "report.exported", None, report="handling", frm=str(d0), to=str(d1))
    leads = Lead.objects.filter(created_at__gte=t0, created_at__lt=t1).select_related("assigned_to", "source").order_by("-created_at")[:5000]
    handlers = {}
    for r in (Activity.objects.filter(lead__in=[l.id for l in leads], user__isnull=False).exclude(kind="assign").values("lead", "user__name").annotate(n=Count("id"))):
        handlers.setdefault(r["lead"], []).append(f'{r["user__name"]} ({r["n"]})')
    return _csv(f"handling-log-{d0}-{d1}.csv",
                ["Received", "Customer", "Phone", "Source", "Campaign", "Owner", "Handled by (actions)", "Status", "First contact", "Deal value"],
                [[l.created_at.strftime("%Y-%m-%d %H:%M"), l.name, l.phone, l.source.name if l.source else "", l.campaign, l.assigned_to.name if l.assigned_to else "",
                  "; ".join(handlers.get(l.id, [])), l.status, l.first_contact_at.strftime("%Y-%m-%d %H:%M") if l.first_contact_at else "", l.deal_value or ""] for l in leads])
