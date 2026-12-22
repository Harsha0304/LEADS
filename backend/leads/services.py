import logging
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.db.models import Count, Q
from django.utils import timezone

from accounts.models import User

from .models import Activity, ExternalRef, Lead, LeadSource, normalize_phone

log = logging.getLogger(__name__)


def pick_agent():
    """Least-loaded assignment: active agent with the fewest open leads (fair, self-balancing)."""
    return (
        User.objects.filter(role=User.Role.AGENT, is_active=True)
        .annotate(open_leads=Count("leads", filter=~Q(leads__status__in=Lead.CLOSED)))
        .order_by("open_leads", "id")
        .first()
    )


def assign_lead(lead: Lead, agent: User | None, by=None, note: str | None = None):
    lead.assigned_to = agent
    lead.assigned_at = timezone.now() if agent else None
    lead.save(update_fields=["assigned_to", "assigned_at", "updated_at"])
    if agent:
        lead.followups.filter(done=False).update(agent=agent)
    Activity.objects.create(lead=lead, user=by, kind=Activity.Kind.ASSIGN,
                            body=note or (f"Assigned to {agent.name}" if agent else "Unassigned"))


def touch_contact(lead: Lead, user: User):
    """Record the first time the owning agent acted on the lead (drives response-time reports + SLA)."""
    if lead.first_contact_at is None and lead.assigned_to_id == user.id:
        Lead.objects.filter(pk=lead.pk, first_contact_at__isnull=True).update(first_contact_at=timezone.now())
        lead.first_contact_at = timezone.now()


def claim_lead(lead_id: int, agent: User):
    """Atomic first-come-first-served claim. Returns the lead, or None if someone else got it."""
    with transaction.atomic():
        n = Lead.objects.filter(pk=lead_id, assigned_to__isnull=True).update(assigned_to=agent, assigned_at=timezone.now())
        if not n:
            return None
        lead = Lead.objects.get(pk=lead_id)
        Activity.objects.create(lead=lead, user=agent, kind=Activity.Kind.ASSIGN, body=f"Claimed by {agent.name}")
    return lead


def change_status(lead: Lead, new_status: str, deal_value=None):
    """Single place that applies a status change, keeping won_at / deal_value consistent."""
    if new_status == lead.status:
        return
    lead.status = new_status
    fields = ["status", "updated_at"]
    if new_status == Lead.Status.WON:
        lead.won_at = timezone.now()
        fields.append("won_at")
        if deal_value not in (None, ""):
            try:
                lead.deal_value = Decimal(str(deal_value))
                fields.append("deal_value")
            except InvalidOperation:
                pass
    elif lead.won_at:
        lead.won_at = None
        lead.deal_value = None
        fields += ["won_at", "deal_value"]
    lead.save(update_fields=fields)


def open_duplicate(phone: str):
    """The open lead that already has this number, if any (a closed lead may come back as a new enquiry)."""
    phone = normalize_phone(phone)
    if not phone:
        return None
    return (Lead.objects.filter(phone=phone).exclude(status__in=Lead.CLOSED)
            .select_related("assigned_to").order_by("-created_at").first())


def ingest_lead(*, source: LeadSource | None, name="", phone="", email="", city="", budget="",
                interest="", message="", campaign="", external_id=None, raw=None, project=None,
                assign_to: User | None = None, actor: User | None = None, notify: bool = True):
    """Create a lead (or attach a repeat enquiry to the existing open one). Returns (lead, created).

    assign_to: give the new lead straight to this person (an agent adding their own walk-in), skipping the pool.
    actor:     the staff member who typed it in (logged, and not alerted about their own lead).
    notify:    False for bulk imports, which send one summary instead of an alert per row."""
    from automation.models import AutomationSettings

    phone = normalize_phone(phone)
    if not phone:
        raise ValueError("phone is required")
    cfg = AutomationSettings.get()
    via = source.name if source else "unknown"
    with transaction.atomic():
        if external_id:
            existing = Lead.objects.filter(external_id=external_id).first()
            if existing:
                return existing, False
            ref = ExternalRef.objects.filter(external_id=external_id).select_related("lead").first()
            if ref:  # already recorded as a repeat enquiry (re-sync / provider retry)
                return ref.lead, False
        dup = Lead.objects.filter(phone=phone).exclude(status__in=Lead.CLOSED).order_by("-created_at").first()
        if dup:
            if external_id:
                ExternalRef.objects.create(external_id=external_id, lead=dup)
            Activity.objects.create(
                lead=dup, user=actor, kind=Activity.Kind.SYSTEM,
                body=f"Repeat enquiry via {via}" + (f" / {campaign}" if campaign else "") + (f": {message}" if message else ""),
            )
            if notify and dup.assigned_to_id and dup.assigned_to_id != getattr(actor, "pk", None):
                from automation import notify as nt
                nt.notify(User.objects.filter(pk=dup.assigned_to_id), "new_lead", f"{dup.name or 'Your lead'} enquired again", f"Via {via}", dup)
            return dup, False
        agent = assign_to or (pick_agent() if cfg.assignment_mode == "auto" else None)
        lead = Lead.objects.create(
            name=name[:160], phone=phone, email=email[:254], city=city[:80], budget=budget[:80],
            interest=interest[:160], message=message, source=source, campaign=campaign[:160], project=project,
            external_id=external_id, raw_payload=raw or {}, assigned_to=agent,
            assigned_at=timezone.now() if agent else None,
        )
        if actor:
            Activity.objects.create(lead=lead, user=actor, kind=Activity.Kind.SYSTEM, body=f"Lead added by {actor.name} (source: {via})")
        if assign_to:
            note = f"Assigned to {agent.name}"
        elif agent:
            note = f"Auto-assigned to {agent.name}"
        elif cfg.assignment_mode == "claim":
            note = "Waiting in the claim pool for an agent to take it"
        else:
            note = "No agent available; left unassigned"
        Activity.objects.create(lead=lead, user=actor if assign_to else None, kind=Activity.Kind.ASSIGN, body=note)
    if notify:
        try:  # never let a notification/WhatsApp problem lose a lead
            from automation import engine
            engine.on_new_lead(lead, actor=actor)
        except Exception:
            log.exception("on_new_lead failed for lead %s", lead.pk)
    return lead, True
