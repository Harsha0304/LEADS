import secrets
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
from rest_framework.permissions import SAFE_METHODS, BasePermission
from rest_framework.response import Response

from accounts.models import User
from accounts.permissions import Perm
from automation import notify as nt
from core import audit
from core.csvfile import csv_response

from . import erase, importer
from .models import Activity, FollowUp, Lead, LeadSource, normalize_phone
from .privacy import policy
from .services import assign_lead, change_status, claim_lead, ingest_lead, open_duplicate, touch_contact


class ActivitySerializer(serializers.ModelSerializer):
    user_name = serializers.CharField(source="user.name", read_only=True, default=None)

    class Meta:
        model = Activity
        fields = ["id", "kind", "body", "status_after", "user", "user_name", "created_at"]
        read_only_fields = ["id", "user", "user_name", "created_at", "kind", "status_after"]


class FollowUpSerializer(serializers.ModelSerializer):
    lead_name = serializers.SerializerMethodField()
    lead_phone = serializers.SerializerMethodField()
    lead_status = serializers.CharField(source="lead.status", read_only=True)
    agent_name = serializers.CharField(source="agent.name", read_only=True)

    def get_lead_name(self, o):
        return o.lead.name or policy(self.context["request"]).phone(o.lead.phone)

    def get_lead_phone(self, o):
        return policy(self.context["request"]).phone(o.lead.phone)

    class Meta:
        model = FollowUp
        fields = ["id", "lead", "lead_name", "lead_phone", "lead_status", "agent", "agent_name", "kind", "due_at", "note",
                  "done", "done_at", "outcome", "outcome_note"]
        read_only_fields = ["id", "agent", "agent_name", "done_at", "lead_name", "lead_phone", "lead_status"]


class LeadSerializer(serializers.ModelSerializer):
    assigned_to_name = serializers.CharField(source="assigned_to.name", read_only=True, default=None)
    source_name = serializers.CharField(source="source.name", read_only=True, default=None)
    project_name = serializers.CharField(source="project.name", read_only=True, default=None)
    phone_visible = serializers.SerializerMethodField()
    window_open = serializers.SerializerMethodField()
    mine = serializers.SerializerMethodField()

    class Meta:
        model = Lead
        fields = ["id", "name", "phone", "phone_visible", "email", "city", "budget", "interest", "message", "source", "source_name",
                  "project", "project_name", "campaign", "status", "assigned_to", "assigned_to_name", "mine", "next_followup_at",
                  "assigned_at", "first_contact_at", "won_at", "deal_value", "wa_unread", "window_open", "created_at", "updated_at"]
        read_only_fields = ["id", "source", "source_name", "project_name", "campaign", "assigned_to", "assigned_to_name", "next_followup_at",
                            "assigned_at", "first_contact_at", "won_at", "deal_value", "wa_unread", "created_at", "updated_at"]

    def validate_project(self, p):
        if p is not None and not p.is_active:
            raise serializers.ValidationError("That project is switched off")
        return p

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


EXPORT_HEADER = ["Name", "Phone", "Email", "City", "Interest", "Budget", "Project", "Message", "Source", "Campaign", "Status",
                 "Agent", "Received", "First contact", "Next follow-up", "Won on", "Deal value"]


def _export_row(lead, pol):
    def when(dt):
        return timezone.localtime(dt).strftime("%Y-%m-%d %H:%M") if dt else ""

    phone = pol.phone(lead.phone)
    if not pol.masked and phone.startswith("+91") and len(phone) == 13:
        phone = phone[3:]  # plain 10 digits: a leading + would be escaped, and Excel shows 12 digits as 9.19E+11
    return [lead.name, phone, "" if pol.masked else lead.email, lead.city, lead.interest, lead.budget,
            lead.project.name if lead.project_id else "", lead.message, lead.source.name if lead.source_id else "", lead.campaign,
            lead.get_status_display(), lead.assigned_to.name if lead.assigned_to_id else "", when(lead.created_at),
            when(lead.first_contact_at), when(lead.next_followup_at), when(lead.won_at), lead.deal_value]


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
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]  # delete: admins only, see destroy()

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

    def destroy(self, request, *args, **kwargs):
        """Permanently delete a lead with its calls, recordings, messages and history. Admins only."""
        if not request.user.can("records.delete"):
            raise PermissionDenied("Only an admin can delete leads")
        lead = self.get_object()
        name, phone, pk = lead.name, lead.phone, lead.pk
        removed = erase.delete_lead(lead)
        lead.pk = pk  # for the audit entry
        audit.log(request, "lead.deleted", lead, name=name, phone=phone, removed=removed)
        return Response({"deleted": True, **removed})

    def create(self, request, *args, **kwargs):
        """Add a lead by hand (walk-in, phone enquiry, referral...). Goes through the same intake as the ad forms,
        so a number that is already an open lead is never added twice and the right people are alerted."""
        ser = self.get_serializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d, u = ser.validated_data, request.user
        dup = open_duplicate(d["phone"])
        if dup:
            visible = u.can("leads.view_all") or dup.assigned_to_id in (None, u.id)
            owner = dup.assigned_to.name if dup.assigned_to else "the new-leads pool"
            return Response({"detail": f"This number is already an open lead ({dup.name or 'no name'}), with {owner}.",
                             "lead": dup.pk if visible else None}, status=status.HTTP_409_CONFLICT)
        source = _manual_source(request.data.get("source"))
        owner = None
        if not u.can("leads.view_all"):
            owner = u  # an agent's own walk-in stays with them
        elif request.data.get("assign_to") and u.can("leads.assign"):
            owner = User.objects.filter(pk=request.data.get("assign_to"), is_active=True, role=User.Role.AGENT).first()
            if owner is None:
                raise serializers.ValidationError({"assign_to": "Choose an active agent"})
        lead, _ = ingest_lead(source=source, name=d.get("name", ""), phone=d["phone"], email=d.get("email", ""), city=d.get("city", ""),
                              budget=d.get("budget", ""), interest=d.get("interest", ""), message=d.get("message", ""),
                              project=d.get("project"), assign_to=owner, actor=u)
        due = request.data.get("followup_at")
        if due and lead.assigned_to_id:
            fs = FollowUpSerializer(data={"lead": lead.pk, "due_at": due, "kind": request.data.get("followup_kind") or "call",
                                          "note": "First follow-up"}, context={"request": request})
            if fs.is_valid():
                fs.save(agent=lead.assigned_to)
                refresh_next_followup(lead)
        audit.log(request, "lead.created_manually", lead, source=source.name)
        lead.refresh_from_db()
        return Response(LeadSerializer(lead, context={"request": request}).data, status=status.HTTP_201_CREATED)

    @action(detail=False, methods=["get"], permission_classes=[Perm("leads.export")])
    def export(self, request):
        """Download leads as CSV. Takes the same ?status=&assigned_to=&search=&pool= as the list, so the file holds exactly
        what is on screen, across all pages. Someone who cannot see phone numbers gets them masked here too."""
        pol = policy(request)
        leads = list(self.filter_queryset(self.get_queryset()).select_related("assigned_to", "source", "project"))
        used = {k: v for k, v in request.query_params.items() if v and k in ("status", "assigned_to", "source", "search", "pool")}
        audit.log(request, "lead.exported", count=len(leads), filters=used)
        return csv_response(f"leads-{timezone.localdate()}.csv", EXPORT_HEADER, (_export_row(x, pol) for x in leads), bom=True)

    @action(detail=False, methods=["post"], url_path="import", permission_classes=[Perm("leads.import")])
    def import_csv(self, request):
        """Upload a CSV. Without commit=1 nothing is saved: the answer is a preview (new / already a lead / no phone).
        With commit=1 every row goes through the normal intake, then one summary alert is sent instead of one per lead."""
        f = request.FILES.get("file")
        if not f:
            raise serializers.ValidationError({"file": "Choose a CSV file"})
        try:
            rows, cols, is_meta = importer.parse(f.read(importer.MAX_BYTES + 1))
        except ValueError as e:
            raise serializers.ValidationError({"file": str(e)})
        src_id = request.data.get("source")
        if src_id:
            source = LeadSource.objects.filter(pk=src_id, is_active=True).first()
            if not source:
                raise serializers.ValidationError({"source": "Unknown source"})
        else:
            source = LeadSource.objects.get_or_create(name="Meta Lead Ads" if is_meta else "CSV import",
                                                      defaults={"kind": "meta" if is_meta else "manual"})[0]
        pol, seen, out = policy(request), set(), []
        existing_ext = set(Lead.objects.filter(external_id__in=[r["external_id"] for r in rows if r["external_id"]])
                           .values_list("external_id", flat=True))
        open_phones = set(Lead.objects.filter(phone__in=[r["phone"] for r in rows if r["phone"]])
                          .exclude(status__in=Lead.CLOSED).values_list("phone", flat=True))
        for r in rows:
            if not r["phone"]:
                st = "invalid"
            elif r["external_id"] in existing_ext or r["phone"] in open_phones or r["phone"] in seen:
                st = "duplicate"
            else:
                st = "new"
            seen.add(r["phone"])
            out.append({**r, "status": st})
        counts = Counter(r["status"] for r in out)
        if str(request.data.get("commit")) not in ("1", "true", "True"):
            return Response({"preview": [{"row": r["row"], "name": r["name"], "phone": pol.phone(r["phone"]) or r["phone_raw"],
                                          "city": r["city"], "campaign": r["campaign"], "status": r["status"]} for r in out[:200]],
                             "counts": counts, "columns": cols, "source": source.name, "total": len(out)})
        created = []
        for r in out:
            if r["status"] == "invalid":
                continue
            lead, new = ingest_lead(source=source, name=r["name"], phone=r["phone"], email=r["email"], city=r["city"],
                                    budget=r["budget"], interest=r["interest"], message=r["message"], campaign=r["campaign"],
                                    external_id=r["external_id"], raw={"import_row": r["row"]}, actor=request.user, notify=False)
            if new:
                created.append(lead)
        n = len(created)
        if n:
            pooled = sum(1 for x in created if not x.assigned_to_id)
            title = f"{n} new lead{'s' if n != 1 else ''} imported from {source.name}"
            if pooled:
                nt.notify(nt.active_agents(), "new_lead", title, f"{pooled} waiting in New leads. Claim them.")
            nt.notify([m for m in nt.active_managers() if m.pk != request.user.pk], "system", title, f"By {request.user.name}")
            for agent_id, k in Counter(x.assigned_to_id for x in created if x.assigned_to_id).items():
                nt.notify(User.objects.filter(pk=agent_id), "new_lead", f"{k} imported lead{'s' if k != 1 else ''} assigned to you", source.name)
        audit.log(request, "lead.imported", source=source.name, created=n, rows=len(out))
        return Response({"created": n, "duplicates": counts.get("duplicate", 0), "invalid": counts.get("invalid", 0),
                         "source": source.name}, status=status.HTTP_201_CREATED)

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
        ser = FollowUpSerializer(data={"lead": lead.pk, "due_at": request.data.get("due_at"), "note": request.data.get("note", ""),
                                       "kind": request.data.get("kind") or FollowUp.Kind.CALL}, context={"request": request})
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
    filterset_fields = ["done", "agent", "lead", "kind"]
    ordering_fields = ["due_at"]
    http_method_names = ["get", "patch", "delete", "head", "options"]
    pagination_class = None

    def get_queryset(self):
        qs = FollowUp.objects.select_related("lead", "agent")
        u = self.request.user
        qs = qs if u.can("leads.view_all") else qs.filter(agent=u)
        when = self.request.query_params.get("when")
        now = timezone.now()
        end = now.astimezone().replace(hour=23, minute=59, second=59)
        if when == "overdue":
            qs = qs.filter(done=False, due_at__lt=now)
        elif when == "today":
            qs = qs.filter(done=False, due_at__lte=end)
        elif when == "upcoming":
            qs = qs.filter(done=False, due_at__gt=end)
        elif when == "done":
            qs = qs.filter(done=True, done_at__gte=now - timedelta(days=14)).order_by("-done_at")
        return qs

    def partial_update(self, request, *args, **kwargs):
        """Mark done (with what happened and, optionally, the next follow-up), reschedule, or edit the note/kind."""
        from automation.models import AutomationSettings

        fu = self.get_object()
        d = request.data
        with transaction.atomic():
            edits = {k: d[k] for k in ("due_at", "note", "kind") if k in d}
            if edits:
                ser = self.get_serializer(fu, data=edits, partial=True)
                ser.is_valid(raise_exception=True)
                fu = ser.save()
                if "due_at" in edits:  # a new time means new reminders
                    FollowUp.objects.filter(pk=fu.pk).update(reminded_at=None, early_reminded_at=None)
            if "done" in d:
                done = d["done"] in (True, "true", "1", 1)
                nxt = d.get("next_due_at")
                if done and not nxt and fu.lead.status not in Lead.CLOSED and AutomationSettings.get().require_next_followup \
                        and not fu.lead.followups.filter(done=False).exclude(pk=fu.pk).exists():
                    raise serializers.ValidationError({"next_due_at": "Schedule the next follow-up before closing this one"})
                outcome = str(d.get("outcome", "") or "")
                if outcome and outcome not in FollowUp.Outcome.values:
                    raise serializers.ValidationError({"outcome": "Invalid outcome"})
                fu.done, fu.done_at = done, (timezone.now() if done else None)
                fu.outcome, fu.outcome_note = (outcome, str(d.get("outcome_note", ""))[:300]) if done else ("", "")
                fu.save(update_fields=["done", "done_at", "outcome", "outcome_note"])
                if done and (fu.outcome or fu.outcome_note):
                    Activity.objects.create(lead=fu.lead, user=request.user, kind=Activity.Kind.NOTE,
                                            body=f"{fu.get_kind_display()} done: {fu.get_outcome_display() if fu.outcome else ''}"
                                                 + (f" ({fu.outcome_note})" if fu.outcome_note else ""))
                    touch_contact(fu.lead, request.user)
                if done and nxt:
                    ns = FollowUpSerializer(data={"lead": fu.lead_id, "due_at": nxt, "kind": d.get("next_kind") or fu.kind,
                                                  "note": str(d.get("next_note", ""))[:300]}, context={"request": request})
                    ns.is_valid(raise_exception=True)
                    ns.save(agent=fu.lead.assigned_to or fu.agent)
        refresh_next_followup(fu.lead)
        fu.refresh_from_db()
        return Response(self.get_serializer(fu).data)

    def destroy(self, request, *args, **kwargs):
        fu = self.get_object()
        lead = fu.lead
        fu.delete()
        refresh_next_followup(lead)
        audit.log(request, "followup.deleted", lead)
        return Response(status=status.HTTP_204_NO_CONTENT)


def _manual_source(raw):
    """The source a person picked when adding a lead by hand, or the plain 'Manual entry' one."""
    if raw:
        s = LeadSource.objects.filter(pk=raw, is_active=True).first()
        if not s:
            raise serializers.ValidationError({"source": "Unknown source"})
        return s
    return LeadSource.objects.get_or_create(name="Manual entry", defaults={"kind": LeadSource.Kind.MANUAL})[0]


class LeadSourceSerializer(serializers.ModelSerializer):
    leads = serializers.IntegerField(source="lead_count", read_only=True, default=0)

    class Meta:
        model = LeadSource
        fields = ["id", "name", "kind", "token", "is_active", "leads"]
        read_only_fields = ["id", "token", "leads"]
        # form-encoded posts omit unticked booleans; a new source should start switched on
        extra_kwargs = {"is_active": {"default": True}}

    def validate_kind(self, k):
        if k not in (LeadSource.Kind.WEBSITE, LeadSource.Kind.MANUAL):
            raise serializers.ValidationError("Meta and Google sources are created by their connections")
        return k

    def to_representation(self, o):
        d = super().to_representation(o)
        if not self.context["request"].user.can("integrations.manage"):
            d.pop("token")  # the token lets anyone post leads in; only admins see it
        return d


class SourceAccess(BasePermission):
    def has_permission(self, request, view):
        u = request.user
        return bool(u and u.is_authenticated and (request.method in SAFE_METHODS or u.can("integrations.manage")))


class LeadSourceViewSet(viewsets.ModelViewSet):
    """Where leads come from. Everyone can list them (to pick one when adding a lead); admins add website forms
    (each gets its own token and public form page) and manual sources like Walk-in or Referral."""
    serializer_class = LeadSourceSerializer
    permission_classes = [SourceAccess]
    pagination_class = None
    http_method_names = ["get", "post", "patch", "head", "options"]  # no delete: leads keep their source

    def get_queryset(self):
        qs = LeadSource.objects.annotate(lead_count=Count("leads")).order_by("kind", "name")
        if not self.request.user.can("integrations.manage"):
            qs = qs.filter(is_active=True)
        return qs

    def perform_create(self, serializer):
        s = serializer.save()
        audit.log(self.request, "source.created", s, kind=s.kind)

    def perform_update(self, serializer):
        s = serializer.save()
        audit.log(self.request, "source.changed", s, fields=list(self.request.data.keys()))

    @action(detail=True, methods=["post"], url_path="new-token")
    def new_token(self, request, pk=None):
        """If a form token leaks (spam), issue a new one; the old form/snippet stops working."""
        s = self.get_object()
        s.token = secrets.token_urlsafe(32)
        s.save(update_fields=["token"])
        audit.log(request, "source.token_rotated", s)
        return Response(self.get_serializer(s).data)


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
