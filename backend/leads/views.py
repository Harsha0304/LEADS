from collections import Counter
from datetime import timedelta

from django.db import transaction
from django.db.models import Count, Max, Min, Q
from django.db.models.functions import TruncDate
from django.utils import timezone
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import filters, serializers, status, viewsets
from rest_framework.decorators import action, api_view
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response

from accounts.models import User
from accounts.permissions import Perm
from automation import notify as nt
from core import audit

from .models import Activity, FollowUp, Lead, normalize_phone
from .privacy import policy
from .services import assign_lead, change_status, claim_lead, touch_contact


class ActivitySerializer(serializers.ModelSerializer):
    user_name = serializers.CharField(source="user.name", read_only=True, default=None)

    class Meta:
        model = Activity
        fields = ["id", "kind", "body", "status_after", "user", "user_name", "created_at"]
        read_only_fields = ["id", "user", "user_name", "created_at", "kind", "status_after"]


class FollowUpSerializer(serializers.ModelSerializer):
    lead_name = serializers.SerializerMethodField()
    lead_phone = serializers.SerializerMethodField()

    def get_lead_name(self, o):
        return o.lead.name or policy(self.context["request"]).phone(o.lead.phone)

    def get_lead_phone(self, o):
        return policy(self.context["request"]).phone(o.lead.phone)

    class Meta:
        model = FollowUp
        fields = ["id", "lead", "lead_name", "lead_phone", "agent", "due_at", "note", "done", "done_at"]
        read_only_fields = ["id", "agent", "done_at", "lead_name", "lead_phone"]


class LeadSerializer(serializers.ModelSerializer):
    assigned_to_name = serializers.CharField(source="assigned_to.name", read_only=True, default=None)
    source_name = serializers.CharField(source="source.name", read_only=True, default=None)
    phone_visible = serializers.SerializerMethodField()
    window_open = serializers.SerializerMethodField()
    mine = serializers.SerializerMethodField()

    class Meta:
        model = Lead
        fields = ["id", "name", "phone", "phone_visible", "email", "city", "budget", "interest", "message", "source", "source_name",
                  "campaign", "status", "assigned_to", "assigned_to_name", "mine", "next_followup_at", "assigned_at",
                  "first_contact_at", "won_at", "deal_value", "wa_unread", "window_open", "created_at", "updated_at"]
        read_only_fields = ["id", "source", "source_name", "campaign", "assigned_to", "assigned_to_name", "next_followup_at",
                            "assigned_at", "first_contact_at", "won_at", "deal_value", "wa_unread", "created_at", "updated_at"]

    def get_phone_visible(self, o):
        return not policy(self.context["request"]).masked

    def get_mine(self, o):
        return o.assigned_to_id == self.context["request"].user.id

    def get_window_open(self, o):
        return bool(o.last_inbound_at and timezone.now() - o.last_inbound_at < timedelta(hours=24))

    def to_representation(self, o):
        d = super().to_representation(o)
        pol = policy(self.context["request"])
        d["phone"] = pol.phone(o.phone)
        if pol.masked:
            d["email"] = ""  # agents never see raw contact details when masking is on
        return d

    def validate_phone(self, v):
        n = normalize_phone(v)
        if not n:
            raise serializers.ValidationError("Enter a valid phone number")
        return n


class LeadSearch(filters.SearchFilter):
    def get_search_fields(self, view, request):
        f = list(super().get_search_fields(view, request))
        if policy(request).masked:  # otherwise agents could guess hidden numbers digit by digit
            f = [x for x in f if x not in ("phone", "email")]
        return f


def refresh_next_followup(lead):
    nxt = lead.followups.filter(done=False).order_by("due_at").first()
    Lead.objects.filter(pk=lead.pk).update(next_followup_at=nxt.due_at if nxt else None)


BULK_ASSIGN_MAX = 2000  # one request moves at most this many leads (keeps the transaction short)


def _bulk_note(old_name, agent):
    if agent:
        return f"Reassigned from {old_name} to {agent.name}" if old_name else f"Assigned to {agent.name}"
    return f"Returned to the claim pool (was with {old_name})" if old_name else "Returned to the claim pool"


class LeadViewSet(viewsets.ModelViewSet):
    serializer_class = LeadSerializer
    filter_backends = [DjangoFilterBackend, LeadSearch, filters.OrderingFilter]
    filterset_fields = ["status", "assigned_to", "source"]
    search_fields = ["name", "phone", "email", "city", "campaign"]
    ordering_fields = ["created_at", "next_followup_at", "updated_at"]
    http_method_names = ["get", "post", "patch", "head", "options"]  # no delete: leads are evidence

    def get_queryset(self):
        qs = Lead.objects.select_related("assigned_to", "source")
        u = self.request.user
        pool = bool(self.request.query_params.get("pool"))
        if u.can("leads.view_all"):
            return qs.filter(assigned_to__isnull=True) if pool else qs
        if self.detail:  # an agent may open a pool lead to decide whether to claim it
            return qs.filter(Q(assigned_to=u) | Q(assigned_to__isnull=True))
        return qs.filter(assigned_to__isnull=True) if pool else qs.filter(assigned_to=u)

    def get_object(self):
        lead = super().get_object()
        u = self.request.user
        if not u.can("leads.view_all") and lead.assigned_to_id != u.id and self.action not in ("retrieve", "claim"):
            raise PermissionDenied("Claim this lead first")
        return lead

    def perform_create(self, serializer):
        u = self.request.user
        agent = not u.can("leads.view_all")
        lead = serializer.save(assigned_to=u if agent else None, assigned_at=timezone.now() if agent else None)
        Activity.objects.create(lead=lead, user=u, kind=Activity.Kind.SYSTEM, body="Lead created manually")

    def perform_update(self, serializer):
        if policy(self.request).masked:
            serializer.validated_data.pop("phone", None)
        serializer.save()

    @action(detail=True, methods=["post"])
    def claim(self, request, pk=None):
        if not request.user.can("leads.claim"):
            raise PermissionDenied("Your role cannot claim leads")
        lead = claim_lead(int(pk), request.user)
        if lead is None:
            owner = Lead.objects.filter(pk=pk).select_related("assigned_to").first()
            who = owner.assigned_to.name if owner and owner.assigned_to else "Someone"
            return Response({"detail": f"Too late. {who} already took this lead."}, status=status.HTTP_409_CONFLICT)
        from automation.models import Notification  # clear everyone else's "claim it" alerts
        Notification.objects.filter(lead=lead, kind="new_lead", is_read=False).exclude(user=request.user).update(is_read=True)
        nt.notify(nt.active_managers(), "claimed", f"{request.user.name} claimed {lead.name or 'a lead'}", "", lead)
        audit.log(request, "lead.claimed", lead)
        return Response(LeadSerializer(lead, context={"request": request}).data)

    @action(detail=True, methods=["get", "post"])
    def activities(self, request, pk=None):
        lead = self.get_object()
        if request.method == "GET":
            return Response(ActivitySerializer(lead.activities.select_related("user"), many=True).data)
        body = str(request.data.get("body", "")).strip()
        new_status = request.data.get("status")
        kind = Activity.Kind.CALL if request.data.get("kind") == "call" else Activity.Kind.NOTE
        if not body and not new_status:
            raise serializers.ValidationError({"body": "Write what the customer said, or change the status"})
        if new_status and new_status not in Lead.Status.values:
            raise serializers.ValidationError({"status": "Invalid status"})
        changed = bool(new_status and new_status != lead.status)
        act = Activity.objects.create(lead=lead, user=request.user, kind=kind, body=body,
                                      status_after=new_status if changed else "")
        touch_contact(lead, request.user)
        if changed:
            old = lead.status
            change_status(lead, new_status, request.data.get("deal_value"))
            audit.log(request, "lead.status_changed", lead, old=old, new=new_status)
        else:
            lead.save(update_fields=["updated_at"])
        return Response(ActivitySerializer(act).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["post"], permission_classes=[Perm("leads.assign")])
    def assign(self, request, pk=None):
        lead = self.get_object()
        try:
            agent = User.objects.get(pk=request.data.get("agent"), is_active=True, role=User.Role.AGENT)
        except (User.DoesNotExist, ValueError, TypeError):
            raise serializers.ValidationError({"agent": "Choose an active agent"})
        assign_lead(lead, agent, by=request.user)
        nt.notify([agent], "new_lead", f"Lead assigned to you: {lead.name or 'lead'}", f"By {request.user.name}", lead)
        audit.log(request, "lead.assigned", lead, agent=agent.pk)
        return Response(LeadSerializer(lead, context={"request": request}).data)

    @action(detail=False, methods=["post"], url_path="bulk-assign", permission_classes=[Perm("leads.assign")])
    def bulk_assign(self, request):
        """Reassign many leads in one go.

        Body: {"agent": <id> | null, "ids": [..]}  or  {"agent": .., "all_matching": true}.
        With all_matching the same ?status=&assigned_to=&search= query string the list uses is applied, so
        "select everything that matches" moves exactly what the manager is looking at, across all pages.
        agent = null returns the leads to the claim pool."""
        raw = request.data.get("agent")
        agent = None
        if raw not in (None, ""):
            try:
                agent = User.objects.get(pk=raw, is_active=True, role=User.Role.AGENT)
            except (User.DoesNotExist, ValueError, TypeError):
                raise serializers.ValidationError({"detail": "Choose an active agent"})
        if request.data.get("all_matching") is True:
            qs, mode = self.filter_queryset(self.get_queryset()), "filter"
        else:
            try:
                ids = [int(i) for i in (request.data.get("ids") or [])]
            except (TypeError, ValueError):
                raise serializers.ValidationError({"detail": "Invalid lead selection"})
            if not ids:
                raise serializers.ValidationError({"detail": "Select at least one lead"})
            qs, mode = self.get_queryset().filter(pk__in=ids), "ids"
        matched = qs.count()
        todo = qs.exclude(assigned_to=agent) if agent else qs.filter(assigned_to__isnull=False)
        rows = list(todo.values_list("pk", "assigned_to_id", "assigned_to__name"))
        if len(rows) > BULK_ASSIGN_MAX:
            raise serializers.ValidationError({"detail": f"That is {len(rows)} leads at once. Narrow the filters to {BULK_ASSIGN_MAX} or fewer and try again."})
        out = {"id": agent.pk, "name": agent.name} if agent else None
        if not rows:
            return Response({"updated": 0, "skipped": matched, "agent": out})
        now = timezone.now()
        pks = [r[0] for r in rows]
        with transaction.atomic():
            for i in range(0, len(pks), 500):
                chunk = pks[i:i + 500]
                Lead.objects.filter(pk__in=chunk).update(assigned_to=agent, assigned_at=now if agent else None, updated_at=now)
                if agent:  # open follow-ups move with the lead, exactly like a single reassign
                    FollowUp.objects.filter(lead_id__in=chunk, done=False).update(agent=agent)
            Activity.objects.bulk_create(
                [Activity(lead_id=pk, user=request.user, kind=Activity.Kind.ASSIGN, body=_bulk_note(old, agent)) for pk, _, old in rows],
                batch_size=500)
        n = len(pks)
        plural = "" if n == 1 else "s"
        if agent:
            nt.notify([agent], "system", f"{n} lead{plural} assigned to you", f"By {request.user.name}")
        for uid, k in Counter(r[1] for r in rows if r[1] and (not agent or r[1] != agent.pk)).items():
            who = f"to {agent.name}" if agent else "back to the claim pool"
            nt.notify(User.objects.filter(pk=uid), "system", f"{k} of your leads {'was' if k == 1 else 'were'} reassigned",
                      f"{request.user.name} moved {'it' if k == 1 else 'them'} {who}")
        audit.log(request, "lead.bulk_assigned", count=n, agent=agent.pk if agent else None, mode=mode)
        return Response({"updated": n, "skipped": matched - n, "agent": out})

    @action(detail=True, methods=["post"])
    def followup(self, request, pk=None):
        lead = self.get_object()
        if not lead.assigned_to_id:
            raise serializers.ValidationError("Assign the lead before scheduling a follow-up")
        ser = FollowUpSerializer(data={"lead": lead.pk, "due_at": request.data.get("due_at"), "note": request.data.get("note", "")},
                                 context={"request": request})
        ser.is_valid(raise_exception=True)
        fu = ser.save(agent=lead.assigned_to)
        refresh_next_followup(lead)
        return Response(FollowUpSerializer(fu, context={"request": request}).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["get"])
    def handlers(self, request, pk=None):
        """Everyone who has worked on this lead, and what they did - for accountability."""
        lead = self.get_object()
        rows = (Activity.objects.filter(lead=lead, user__isnull=False).exclude(kind="assign")
                .values("user", "user__name")
                .annotate(actions=Count("id"), calls=Count("id", filter=Q(kind="call")), whatsapp=Count("id", filter=Q(kind="whatsapp")),
                          first=Min("created_at"), last=Max("created_at")).order_by("first"))
        owners = [{"text": a.body, "at": a.created_at, "by": a.user.name if a.user else "System"}
                  for a in lead.activities.filter(kind="assign").select_related("user").order_by("created_at")]
        return Response({
            "handlers": [{"id": r["user"], "name": r["user__name"], "actions": r["actions"], "calls": r["calls"],
                          "whatsapp": r["whatsapp"], "first": r["first"], "last": r["last"]} for r in rows],
            "ownership": owners,
        })


class FollowUpViewSet(viewsets.ModelViewSet):
    serializer_class = FollowUpSerializer
    filterset_fields = ["done", "agent", "lead"]
    ordering_fields = ["due_at"]
    http_method_names = ["get", "patch", "head", "options"]
    pagination_class = None

    def get_queryset(self):
        qs = FollowUp.objects.select_related("lead")
        u = self.request.user
        qs = qs if u.can("leads.view_all") else qs.filter(agent=u)
        when = self.request.query_params.get("when")
        now = timezone.now()
        if when == "overdue":
            qs = qs.filter(done=False, due_at__lt=now)
        elif when == "today":
            end = now.astimezone().replace(hour=23, minute=59, second=59)
            qs = qs.filter(done=False, due_at__lte=end)
        return qs

    def partial_update(self, request, *args, **kwargs):
        fu = self.get_object()
        if "done" in request.data:
            done = bool(request.data["done"])
            fu.done, fu.done_at = done, (timezone.now() if done else None)
            fu.save(update_fields=["done", "done_at"])
        if "due_at" in request.data:
            ser = self.get_serializer(fu, data={"due_at": request.data["due_at"]}, partial=True)
            ser.is_valid(raise_exception=True)
            ser.save()
        refresh_next_followup(fu.lead)
        return Response(self.get_serializer(fu).data)


@api_view(["GET"])
def dashboard(request):
    u = request.user
    mgr = u.can("leads.view_all")
    qs = Lead.objects.all() if mgr else Lead.objects.filter(assigned_to=u)
    now = timezone.now()
    today = now.astimezone().date()
    fu = FollowUp.objects.filter(done=False)
    if not mgr:
        fu = fu.filter(agent=u)

    by_status = {r["status"]: r["n"] for r in qs.values("status").annotate(n=Count("id"))}
    total = sum(by_status.values())
    won = by_status.get("won", 0)

    week = now - timedelta(days=7)
    cur7 = qs.filter(created_at__gte=week).count()
    prev7 = qs.filter(created_at__gte=now - timedelta(days=14), created_at__lt=week).count()

    days = [today - timedelta(days=i) for i in range(13, -1, -1)]
    per_day = {r["d"]: r["n"] for r in qs.filter(created_at__date__gte=days[0]).annotate(d=TruncDate("created_at")).values("d").annotate(n=Count("id"))}

    sources = []
    for r in qs.values("source__name").annotate(n=Count("id"), w=Count("id", filter=Q(status="won"))):
        sources.append({"name": r["source__name"] or "Unknown", "leads": r["n"], "won": r["w"]})

    acts = Activity.objects.select_related("user", "lead")
    if not mgr:
        acts = acts.filter(lead__assigned_to=u)
    pol = policy(request)
    recent = [{"id": a.id, "kind": a.kind, "body": a.body[:140], "user": a.user.name if a.user else "System",
               "lead_id": a.lead_id, "lead_name": a.lead.name or pol.phone(a.lead.phone), "at": a.created_at}
              for a in acts.order_by("-created_at")[:8]]

    data = {
        "kpis": {
            "total": total, "new_today": qs.filter(created_at__date=today).count(), "last7": cur7, "prev7": prev7,
            "won": won, "conversion": round(100 * won / total, 1) if total else 0,
            "overdue_followups": fu.filter(due_at__lt=now).count(),
            "due_today": fu.filter(due_at__date=today, due_at__gte=now).count(),
            "unassigned": Lead.objects.filter(assigned_to__isnull=True).exclude(status__in=Lead.CLOSED).count(),
            "calls_today": acts.filter(kind="call", created_at__date=today).count(),
            "unread_whatsapp": qs.filter(wa_unread__gt=0).count(),
        },
        "by_status": by_status,
        "trend": [{"date": d.isoformat(), "count": per_day.get(d, 0)} for d in days],
        "sources": sources,
        "recent": recent,
    }
    if mgr:
        week_calls = {r["user"]: r["n"] for r in Activity.objects.filter(kind="call", created_at__gte=week).values("user").annotate(n=Count("id"))}
        data["agents"] = [
            {"id": a.id, "name": a.name, "open": a.open_n, "won": a.won_n, "overdue": a.overdue_n, "calls7": week_calls.get(a.id, 0)}
            for a in User.objects.filter(role=User.Role.AGENT, is_active=True).annotate(
                open_n=Count("leads", filter=~Q(leads__status__in=Lead.CLOSED), distinct=True),
                won_n=Count("leads", filter=Q(leads__status="won"), distinct=True),
                overdue_n=Count("followups", filter=Q(followups__done=False, followups__due_at__lt=now), distinct=True),
            ).order_by("-won_n", "name")
        ]
    return Response(data)
