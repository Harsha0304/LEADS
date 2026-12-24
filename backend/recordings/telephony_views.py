import hmac
import logging
import uuid

from django.conf import settings
from core.dynamic import conf
from django.http import HttpResponse
from rest_framework import serializers
from rest_framework.decorators import api_view, authentication_classes, permission_classes, throttle_classes
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle, UserRateThrottle

from core import audit
from leads.models import Activity, Lead
from leads.webhooks import IntakeThrottle  # reuse the "intake" rate limit

from . import telephony
from .models import CallLog, Recording

log = logging.getLogger(__name__)


@api_view(["POST"])
def call_lead(request, pk):
    """Agent taps 'Call via office line' in the Android app: rings the agent's phone, then bridges the customer.
    Calls are only ever started from the app. The website has no call button, and this refuses it too."""
    if request.headers.get("X-Client", "").lower() != "app":
        return Response({"detail": "Calls can only be started from the Android app."}, status=403)
    if not telephony.configured():
        raise serializers.ValidationError("Cloud telephony is not configured")
    u = request.user
    if not u.can("calls.office_line"):
        return Response({"detail": "Your role cannot use the office line"}, status=403)
    try:
        lead = Lead.objects.get(pk=pk) if u.can("leads.view_all") else Lead.objects.get(pk=pk, assigned_to=u)
    except Lead.DoesNotExist:
        return Response(status=404)
    if not u.phone:
        raise serializers.ValidationError("Your profile has no phone number; ask an admin to add it")
    from leads.models import normalize_phone
    cb = f"{conf.PUBLIC_API_URL}/api/webhooks/telephony/?secret={conf.TELEPHONY_WEBHOOK_SECRET}"
    try:
        sid = telephony.start_call(normalize_phone(u.phone), lead.phone, cb)
    except Exception:
        log.exception("start_call failed")
        raise serializers.ValidationError("Could not place the call. Try again.")
    CallLog.objects.create(lead=lead, agent=u, provider_sid=sid)
    from leads.services import touch_contact
    touch_contact(lead, u)
    audit.log(request, "call.started", lead, sid=sid)
    return Response({"ok": True, "detail": "Your phone will ring shortly; answer to be connected."}, status=202)


class DialThrottle(UserRateThrottle):
    scope = "dial"  # nobody places this many calls a minute; stops a script from harvesting numbers


@api_view(["POST"])
@throttle_classes([DialThrottle, UserRateThrottle])
def dial_number(request, pk):
    """Agent taps 'Call from SIM' in the Android app: hands over the real number for the phone's dialer.
    Everything else the agent receives has the number masked, so this is only given for a lead they own, one at a
    time, and every request is audit-logged."""
    if request.headers.get("X-Client", "").lower() != "app":
        return Response({"detail": "Calls can only be started from the Android app."}, status=403)
    u = request.user
    if not u.can("calls.sim_record"):
        return Response({"detail": "Your role cannot call from the SIM"}, status=403)
    lead = Lead.objects.filter(pk=pk).first()
    if not lead or not (u.can("leads.view_all") or lead.assigned_to_id == u.id):
        return Response({"detail": "This lead is not assigned to you"}, status=404)
    audit.log(request, "call.sim_dialed", lead)
    return Response({"phone": lead.phone})


class TelephonyThrottle(IntakeThrottle):
    pass


@api_view(["POST"])
@authentication_classes([])
@permission_classes([AllowAny])
@throttle_classes([TelephonyThrottle])
def telephony_webhook(request):
    secret = request.GET.get("secret", "")
    if not conf.TELEPHONY_WEBHOOK_SECRET or not hmac.compare_digest(secret, conf.TELEPHONY_WEBHOOK_SECRET):
        audit.log(request, "telephony.bad_secret")
        return HttpResponse(status=403)
    d = request.data
    sid = str(d.get("CallSid", ""))
    call = CallLog.objects.select_related("lead", "agent").filter(provider_sid=sid).first()
    if not call:
        return HttpResponse("unknown call")  # 200 so the provider doesn't retry forever
    if call.processed:
        return HttpResponse("ok")
    try:
        duration = int(d.get("ConversationDuration") or d.get("Duration") or 0)
    except (TypeError, ValueError):
        duration = 0
    call.status, call.duration_seconds = str(d.get("Status", ""))[:24], duration
    url = str(d.get("RecordingUrl", ""))

    if url:
        try:
            data = telephony.fetch_recording(url)
        except Exception:
            log.exception("recording fetch failed for %s", sid)
            call.save(update_fields=["status", "duration_seconds"])
            return HttpResponse(status=502)  # provider retries the callback
        rid = uuid.uuid4()
        now = telephony.now()
        key = f"recordings/{now:%Y/%m}/lead-{call.lead_id}/{rid}.mp3"
        etag = telephony.store(key, data, "audio/mpeg").get("ETag", "").strip('"')
        Recording.objects.create(
            id=rid, lead=call.lead, agent=call.agent, s3_key=key, content_type="audio/mpeg", size_bytes=len(data),
            duration_seconds=duration, started_at=call.created_at, source="telephony", etag=etag,
            consent_announced=settings.TELEPHONY_ANNOUNCES_RECORDING, status=Recording.Status.UPLOADED,
        )
        Activity.objects.create(lead=call.lead, user=call.agent, kind=Activity.Kind.CALL,
                                body=f"Office-line call ({duration // 60}m {duration % 60}s), recording saved")
    else:
        Activity.objects.create(lead=call.lead, user=call.agent, kind=Activity.Kind.CALL,
                                body=f"Office-line call ended: {call.status or 'not connected'} (no recording)")
    call.processed = True
    call.save(update_fields=["status", "duration_seconds", "processed"])
    return HttpResponse("ok")
