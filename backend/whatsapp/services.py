import logging
from datetime import timedelta

from django.utils import timezone

from automation import notify as nt
from leads.models import Activity, Lead, LeadSource, normalize_phone
from leads.services import ingest_lead, touch_contact

from . import client
from .models import WhatsAppMessage, WhatsAppTemplate

log = logging.getLogger(__name__)
WINDOW = timedelta(hours=24)


def window_open(lead: Lead) -> bool:
    return bool(lead.last_inbound_at and timezone.now() - lead.last_inbound_at < WINDOW)


def render_params(tpl: WhatsAppTemplate, lead: Lead) -> list[str]:
    agent = lead.assigned_to.name if lead.assigned_to_id else "our team"
    vals = {"name": lead.name or "there", "first_name": (lead.name or "there").split()[0], "campaign": lead.campaign or "our project",
            "interest": lead.interest or "your enquiry", "city": lead.city or "", "agent": agent}
    return [vals.get(v, "") for v in (tpl.variables or [])]


def render_preview(tpl: WhatsAppTemplate, params: list[str]) -> str:
    text = tpl.body
    for i, p in enumerate(params, 1):
        text = text.replace("{{%d}}" % i, p)
    return text


def send_to_lead(lead: Lead, *, user=None, text: str | None = None, template: WhatsAppTemplate | None = None,
                 automated: bool = False) -> WhatsAppMessage:
    """Send via the single company number and record who sent it. Raises client.WhatsAppError on failure
    (the failed attempt is still stored so it shows up in the thread)."""
    if bool(text) == bool(template):
        raise ValueError("Provide either text or a template")
    if text and not window_open(lead):
        raise client.WhatsAppError("The 24-hour reply window is closed. Send an approved template instead.")
    params = render_params(template, lead) if template else []
    msg = WhatsAppMessage(lead=lead, direction="out", sent_by=user, automated=automated, kind="template" if template else "text",
                          body=render_preview(template, params) if template else text, template_name=template.name if template else "")
    try:
        msg.wa_id = client.send_template(lead.phone, template.name, template.language, params) if template else client.send_text(lead.phone, text)
        msg.state = "sent"
    except client.WhatsAppError as e:
        msg.state, msg.error = "failed", str(e)
        msg.save()
        raise
    msg.save()
    if user is not None:
        touch_contact(lead, user)
        Activity.objects.create(lead=lead, user=user, kind=Activity.Kind.WHATSAPP, body=f"WhatsApp sent: {msg.body[:120]}")
    return msg


# ───────── inbound webhook processing ─────────
def _body_of(m: dict) -> tuple[str, str]:
    t = m.get("type", "text")
    if t == "text":
        return "text", (m.get("text") or {}).get("body", "")
    if t in ("image", "video", "audio", "document", "sticker"):
        cap = (m.get(t) or {}).get("caption", "")
        return t, f"[{t}]" + (f" {cap}" if cap else "")
    if t == "button":
        return "text", (m.get("button") or {}).get("text", "")
    if t == "interactive":
        i = m.get("interactive") or {}
        return "text", (i.get("button_reply") or i.get("list_reply") or {}).get("title", "[reply]")
    return "other", f"[{t}]"


def handle_value(value: dict):
    names = {c.get("wa_id"): (c.get("profile") or {}).get("name", "") for c in value.get("contacts", [])}
    for m in value.get("messages", []):
        wa_id = m.get("id")
        if wa_id and WhatsAppMessage.objects.filter(wa_id=wa_id).exists():
            continue  # Meta retries deliveries; stay idempotent
        phone = normalize_phone(m.get("from", ""))
        if not phone:
            continue
        kind, body = _body_of(m)
        lead = Lead.objects.filter(phone=phone).exclude(status__in=Lead.CLOSED).order_by("-created_at").first() \
            or Lead.objects.filter(phone=phone).order_by("-created_at").first()
        new = False
        if not lead:
            src, _ = LeadSource.objects.get_or_create(name="WhatsApp", defaults={"kind": "manual"})
            lead, new = ingest_lead(source=src, name=names.get(m.get("from"), ""), phone=phone, message=body,
                                    campaign="WhatsApp enquiry", external_id=None)
        now = timezone.now()
        WhatsAppMessage.objects.create(lead=lead, direction="in", wa_id=wa_id, kind=kind, body=body, state="received")
        updates = {"last_inbound_at": now, "wa_unread": lead.wa_unread + 1}
        if lead.status == "unreachable":
            updates["status"] = "contacted"
        Lead.objects.filter(pk=lead.pk).update(**updates)
        lead.refresh_from_db()
        if not new:  # brand-new leads already triggered new-lead notifications
            owner = [lead.assigned_to] if lead.assigned_to_id else list(nt.active_managers())
            nt.notify(owner, "message", f"WhatsApp from {lead.name or 'customer'}", body[:120], lead)
    for st in value.get("statuses", []):
        order = ["queued", "sent", "delivered", "read"]
        new_state = st.get("status")
        msg = WhatsAppMessage.objects.filter(wa_id=st.get("id")).first()
        if not msg:
            continue
        if new_state == "failed":
            err = ((st.get("errors") or [{}])[0]).get("title", "Delivery failed")
            WhatsAppMessage.objects.filter(pk=msg.pk).update(state="failed", error=err[:300])
        elif new_state in order and order.index(new_state) > order.index(msg.state if msg.state in order else "queued"):
            WhatsAppMessage.objects.filter(pk=msg.pk).update(state=new_state)
