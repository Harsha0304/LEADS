import hashlib
import hmac
import json

from django.conf import settings
from core.dynamic import conf
from django.db.models import OuterRef, Q, Subquery
from django.http import HttpResponse
from rest_framework import serializers, viewsets
from rest_framework.exceptions import PermissionDenied
from rest_framework.decorators import api_view, authentication_classes, permission_classes, throttle_classes
from rest_framework.permissions import AllowAny, BasePermission, SAFE_METHODS
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle, UserRateThrottle

from core import audit
from leads.models import Lead
from leads.models import Activity
from leads.privacy import policy
from leads.services import touch_contact

from . import client, services
from .models import QuickMessage, WhatsAppMessage, WhatsAppTemplate


class WebhookThrottle(AnonRateThrottle):
    scope = "intake"


class SendThrottle(UserRateThrottle):
    scope = "wa_send"


@api_view(["GET", "POST"])
@authentication_classes([])
@permission_classes([AllowAny])
@throttle_classes([WebhookThrottle])
def whatsapp_webhook(request):
    """Meta calls this for inbound customer messages and delivery receipts."""
    if request.method == "GET":
        ok = (conf.WHATSAPP_VERIFY_TOKEN and request.GET.get("hub.mode") == "subscribe"
              and hmac.compare_digest(request.GET.get("hub.verify_token", ""), conf.WHATSAPP_VERIFY_TOKEN))
        return HttpResponse(request.GET.get("hub.challenge", ""), status=200) if ok else HttpResponse(status=403)

    if not conf.WHATSAPP_APP_SECRET:
        return HttpResponse(status=503)
    expected = "sha256=" + hmac.new(conf.WHATSAPP_APP_SECRET.encode(), request.body, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(request.headers.get("X-Hub-Signature-256", ""), expected):
        audit.log(request, "intake.whatsapp_bad_signature")
        return HttpResponse(status=403)
    try:
        payload = json.loads(request.body)
    except ValueError:
        return HttpResponse(status=400)
    for entry in payload.get("entry", []):
        for ch in entry.get("changes", []):
            if ch.get("field") == "messages":
                services.handle_value(ch.get("value") or {})
    return HttpResponse("ok")


def _visible_leads(request):
    u = request.user
    return Lead.objects.all() if u.can("whatsapp.view_all") else Lead.objects.filter(assigned_to=u)


class MessageSerializer(serializers.ModelSerializer):
    sent_by_name = serializers.CharField(source="sent_by.name", read_only=True, default=None)

    class Meta:
        model = WhatsAppMessage
        fields = ["id", "direction", "channel", "kind", "body", "template_name", "state", "error", "sent_by", "sent_by_name", "automated", "created_at"]


@api_view(["GET"])
def conversations(request):
    """Inbox list: every lead with WhatsApp history, newest first. Agents only see their own leads."""
    last = WhatsAppMessage.objects.filter(lead=OuterRef("pk")).order_by("-created_at")
    qs = (_visible_leads(request).filter(wa_messages__isnull=False).distinct()
          .annotate(last_body=Subquery(last.values("body")[:1]), last_at=Subquery(last.values("created_at")[:1]),
                    last_dir=Subquery(last.values("direction")[:1]))
          .select_related("assigned_to").order_by("-last_at"))
    if request.query_params.get("unread"):
        qs = qs.filter(wa_unread__gt=0)
    q = request.query_params.get("search")
    if q:
        f = Q(name__icontains=q)
        if not policy(request).masked:
            f |= Q(phone__icontains=q)
        qs = qs.filter(f)
    pol = policy(request)
    out = [{"lead": l.id, "name": l.name or pol.phone(l.phone), "phone": pol.phone(l.phone), "owner": l.assigned_to.name if l.assigned_to else None,
            "last_body": (l.last_body or "")[:90], "last_at": l.last_at, "last_dir": l.last_dir, "unread": l.wa_unread,
            "window_open": services.window_open(l), "status": l.status} for l in qs[:100]]
    return Response({"results": out, "configured": client.configured()})


@api_view(["GET", "POST"])
@throttle_classes([SendThrottle, UserRateThrottle])
def lead_messages(request, pk):
    try:
        lead = _visible_leads(request).select_related("assigned_to").get(pk=pk)
    except Lead.DoesNotExist:
        return Response(status=404)
    if request.method == "GET":
        if lead.wa_unread and (lead.assigned_to_id == request.user.id or request.user.can("whatsapp.view_all")):
            Lead.objects.filter(pk=lead.pk).update(wa_unread=0)
        msgs = lead.wa_messages.select_related("sent_by")
        return Response({"messages": MessageSerializer(msgs, many=True).data, "window_open": services.window_open(lead),
                         "configured": client.configured()})
    if not request.user.can("whatsapp.send"):
        raise PermissionDenied("Your role cannot send WhatsApp messages")
    text = str(request.data.get("text", "")).strip()
    tpl_id = request.data.get("template")
    if not client.configured():
        raise serializers.ValidationError("WhatsApp is not connected yet. Ask an admin to configure it.")
    if tpl_id:
        tpl = WhatsAppTemplate.objects.filter(pk=tpl_id, is_active=True).first()
        if not tpl:
            raise serializers.ValidationError("Unknown template")
        text = ""
    elif not text or len(text) > 1500:
        raise serializers.ValidationError("Write a message (max 1500 characters)")
    else:
        tpl = None
    try:
        msg = services.send_to_lead(lead, user=request.user, text=text or None, template=tpl)
    except client.WhatsAppError as e:
        raise serializers.ValidationError(str(e))
    audit.log(request, "whatsapp.sent", lead, template=bool(tpl))
    return Response(MessageSerializer(msg).data, status=201)


class TemplateSerializer(serializers.ModelSerializer):
    class Meta:
        model = WhatsAppTemplate
        fields = ["id", "name", "language", "label", "body", "variables", "purpose", "is_active"]


class IsAdminOrReadOnly(BasePermission):
    def has_permission(self, request, view):
        u = request.user
        if not (u and u.is_authenticated):
            return False
        return request.method in SAFE_METHODS or u.can("settings.manage")


class TemplateViewSet(viewsets.ModelViewSet):
    serializer_class = TemplateSerializer
    permission_classes = [IsAdminOrReadOnly]
    pagination_class = None
    http_method_names = ["get", "post", "patch", "head", "options"]

    def get_queryset(self):
        qs = WhatsAppTemplate.objects.all()
        return qs if self.request.user.can("settings.manage") else qs.filter(is_active=True)


@api_view(["POST"])
@throttle_classes([SendThrottle, UserRateThrottle])
def personal_message(request, pk):
    """WhatsApp from the agent's own phone (until the company number is approved by Meta).
    direction=out: log the message and return the wa.me link that opens WhatsApp with it ready to send.
    direction=in:  the agent notes what the customer replied, so the conversation stays in the lead's history.
    The app cannot see whether it was really sent or delivered; the log records that the agent opened it."""
    if not request.user.can("whatsapp.personal"):
        raise PermissionDenied("Your role cannot message customers from your own WhatsApp")
    lead = Lead.objects.filter(pk=pk).first()
    u = request.user
    if not lead or not (u.can("leads.view_all") or lead.assigned_to_id == u.id):
        return Response(status=404)
    text = str(request.data.get("text", "")).strip()
    if not text or len(text) > 1500:
        raise serializers.ValidationError({"text": "Write a message (max 1500 characters)"})
    inbound = request.data.get("direction") == "in"
    msg = WhatsAppMessage.objects.create(lead=lead, direction="in" if inbound else "out", channel="personal", kind="text", body=text,
                                         state="received" if inbound else "sent", sent_by=u)
    if inbound:
        Activity.objects.create(lead=lead, user=u, kind=Activity.Kind.WHATSAPP, body=f"Customer replied on WhatsApp (noted by {u.name}): {text[:200]}")
    else:
        Activity.objects.create(lead=lead, user=u, kind=Activity.Kind.WHATSAPP, body=f"WhatsApp from own phone: {text[:200]}")
    touch_contact(lead, u)
    lead.save(update_fields=["updated_at"])
    audit.log(request, "whatsapp.personal_logged", lead, direction=msg.direction)
    out = MessageSerializer(msg).data
    if not inbound:
        from urllib.parse import quote
        out["url"] = f"https://wa.me/{client.to_wa_number(lead.phone)}?text={quote(text)}"
    return Response(out, status=201)


class QuickMessageSerializer(serializers.ModelSerializer):
    class Meta:
        model = QuickMessage
        fields = ["id", "title", "body", "is_active"]


class QuickMessageViewSet(viewsets.ModelViewSet):
    """Ready-made texts for the own-WhatsApp composer. Everyone reads the active ones; settings managers edit them."""
    serializer_class = QuickMessageSerializer
    permission_classes = [IsAdminOrReadOnly]
    pagination_class = None
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]

    def get_queryset(self):
        qs = QuickMessage.objects.all()
        return qs if self.request.user.can("settings.manage") else qs.filter(is_active=True)
