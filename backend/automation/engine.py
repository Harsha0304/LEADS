"""Automation rules. on_new_lead() runs instantly when a lead arrives; run_cycle() runs every minute
(`python manage.py run_automations --loop`) for everything time-based."""
import logging
from datetime import timedelta

from django.db.models import Q
from django.utils import timezone

from leads.models import Activity, FollowUp, Lead
from leads.services import assign_lead, pick_agent
from whatsapp import client as wa_client
from whatsapp import services as wa

from . import notify as nt
from .models import AutomationSettings, CampaignRule, Notification

log = logging.getLogger(__name__)


def _welcome_template(cfg, lead):
    hay = f"{lead.campaign} {lead.source.name if lead.source_id else ''}".lower()
    for rule in CampaignRule.objects.filter(is_active=True, template__is_active=True).select_related("template"):
        if rule.keyword.lower() in hay:
            return rule.template
    return cfg.welcome_template if cfg.welcome_template and cfg.welcome_template.is_active else None


def on_new_lead(lead: Lead, actor=None):
    cfg = AutomationSettings.get()
    label = lead.name or "New lead"
    detail = " · ".join(x for x in [lead.interest, lead.project.name if lead.project_id else "", lead.city, lead.campaign] if x)
    me = getattr(actor, "pk", None)

    def others(users):  # nobody is alerted about a lead they typed in themselves
        return [u for u in users if u.pk != me]

    if lead.assigned_to_id:
        nt.notify(others([lead.assigned_to]), "new_lead", f"New lead assigned: {label}", detail, lead)
        nt.notify(others(nt.active_managers()), "new_lead", f"New lead: {label} → {lead.assigned_to.name}", detail, lead)
    else:  # claim pool: shout to every agent so someone grabs it
        nt.notify(others(list(nt.active_agents()) + list(nt.active_managers())), "new_lead", f"New lead — claim it: {label}", detail, lead)

    if cfg.welcome_enabled and wa_client.configured() and lead.source and lead.source.name != "WhatsApp":
        tpl = _welcome_template(cfg, lead)
        if tpl:
            try:
                wa.send_to_lead(lead, template=tpl, automated=True)
                Activity.objects.create(lead=lead, kind=Activity.Kind.SYSTEM, body=f"Automated WhatsApp sent: {tpl.label or tpl.name}")
            except Exception as e:
                Activity.objects.create(lead=lead, kind=Activity.Kind.SYSTEM, body=f"Automated WhatsApp failed: {e}")


EARLY_REMINDER = timedelta(minutes=15)
CYCLE_EVERY = timedelta(seconds=55)


def maybe_run_cycle(now=None) -> bool:
    """Run the automations if nobody has in the last minute. Called from the notification poll every open browser
    and phone makes, so reminders and claim timeouts keep working even when the separate worker process is not
    running. The conditional UPDATE lets exactly one request (across all gunicorn workers) win each minute."""
    now = now or timezone.now()
    AutomationSettings.get()
    won = AutomationSettings.objects.filter(pk=1).filter(
        Q(last_cycle_at__isnull=True) | Q(last_cycle_at__lt=now - CYCLE_EVERY)).update(last_cycle_at=now)
    if not won:
        return False
    try:
        run_cycle(now, mark=False)
    except Exception:
        log.exception("automation cycle failed")
    return True


def run_cycle(now=None, mark=True) -> dict:
    now = now or timezone.now()
    cfg = AutomationSettings.get()
    if mark:
        AutomationSettings.objects.filter(pk=1).update(last_cycle_at=now)
    stats = {"claim_timeouts": 0, "sla_alerts": 0, "followup_reminders": 0, "nudges": 0}

    # 1. Unclaimed leads past the timeout get auto-assigned to the least busy agent
    if cfg.assignment_mode == "claim":
        cutoff = now - timedelta(minutes=cfg.claim_timeout_minutes)
        for lead in Lead.objects.filter(assigned_to__isnull=True, created_at__lt=cutoff).exclude(status__in=Lead.CLOSED):
            agent = pick_agent()
            if not agent:
                continue
            assign_lead(lead, agent, note=f"Nobody claimed it in {cfg.claim_timeout_minutes} min; auto-assigned to {agent.name}")
            nt.notify([agent], "new_lead", f"Lead assigned to you: {lead.name or lead.phone}", "Unclaimed lead auto-assigned", lead)
            stats["claim_timeouts"] += 1

    # 2. SLA: owner hasn't made first contact in time → alert the agent and the managers (once per lead)
    sla_cut = now - timedelta(minutes=cfg.sla_minutes)
    for lead in Lead.objects.filter(assigned_to__isnull=False, first_contact_at__isnull=True, assigned_at__lt=sla_cut) \
            .exclude(status__in=Lead.CLOSED).select_related("assigned_to"):
        if Notification.objects.filter(lead=lead, kind="sla").exists():
            continue
        txt = f"{lead.name or 'Lead'} waiting {cfg.sla_minutes}+ min with no contact"
        nt.notify([lead.assigned_to], "sla", "Contact this lead now", txt, lead)
        nt.notify(nt.active_managers(), "sla", f"SLA breach: {lead.assigned_to.name}", txt, lead)
        stats["sla_alerts"] += 1

    # 3. Follow-up reminders: a heads-up 15 minutes before, then again at the due time
    if cfg.followup_reminders:
        soon = now + EARLY_REMINDER
        for fu in FollowUp.objects.filter(done=False, early_reminded_at__isnull=True, reminded_at__isnull=True,
                                          due_at__gt=now, due_at__lte=soon).select_related("lead", "agent"):
            mins = max(1, round((fu.due_at - now).total_seconds() / 60))
            nt.notify([fu.agent], "followup", f"In {mins} min: {fu.get_kind_display().lower()} with {fu.lead.name or 'lead'}",
                      fu.note or "Get ready", fu.lead)
            FollowUp.objects.filter(pk=fu.pk).update(early_reminded_at=now)
            stats["followup_reminders"] += 1
        for fu in FollowUp.objects.filter(done=False, reminded_at__isnull=True, due_at__lte=now).select_related("lead", "agent"):
            nt.notify([fu.agent], "followup", f"Follow-up due: {fu.get_kind_display().lower()} with {fu.lead.name or 'lead'}",
                      fu.note or "Call back", fu.lead)
            FollowUp.objects.filter(pk=fu.pk).update(reminded_at=now)
            stats["followup_reminders"] += 1

    # 4. Stale-lead WhatsApp nudge (once per lead, only if the customer has not been in touch recently)
    if cfg.nudge_enabled and cfg.nudge_template and cfg.nudge_template.is_active and wa_client.configured():
        cutoff = now - timedelta(days=cfg.nudge_after_days)
        for lead in Lead.objects.filter(status__in=["new", "contacted", "unreachable"], nudged_at__isnull=True,
                                        assigned_to__isnull=False, updated_at__lt=cutoff).select_related("assigned_to"):
            if lead.last_inbound_at and lead.last_inbound_at > cutoff:
                continue
            try:
                wa.send_to_lead(lead, template=cfg.nudge_template, automated=True)
                Activity.objects.create(lead=lead, kind=Activity.Kind.SYSTEM, body="Automated follow-up nudge sent on WhatsApp")
                stats["nudges"] += 1
            except Exception as e:
                log.warning("nudge failed for %s: %s", lead.pk, e)
            Lead.objects.filter(pk=lead.pk).update(nudged_at=now)

    # 5. Meta Lead Ads pull: catches leads the webhook missed and brings in history (short when run from a poll)
    try:
        from leads import meta_sync
        r = meta_sync.maybe_sync(budget=45 if mark else 8)
        stats["meta_pulled"] = (r or {}).get("created", 0)
    except Exception:
        log.exception("Meta sync failed")
    return stats
