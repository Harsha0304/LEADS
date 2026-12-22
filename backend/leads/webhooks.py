"""Public lead-intake endpoints. Each one authenticates the *sender* (not a user):
- Meta:    HMAC-SHA256 signature (X-Hub-Signature-256) using the app secret
- Google:  shared secret key inside the payload (google_key)
- Website: per-source token in the X-Source-Token header
All are throttled; none expose lead data back to the caller.
"""
import hashlib
import hmac
import json
import logging

from core.dynamic import conf
from django.http import HttpResponse
from rest_framework.decorators import api_view, authentication_classes, permission_classes, throttle_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle

from core import audit

from . import meta_sync
from .models import LeadSource
from .services import ingest_lead

log = logging.getLogger(__name__)


class IntakeThrottle(AnonRateThrottle):
    scope = "intake"


def _source(kind, name):
    src, _ = LeadSource.objects.get_or_create(name=name, defaults={"kind": kind})
    return src


def _public(fn):
    # api_view must wrap last so it sees the policy attributes set by the others.
    for deco in (
        authentication_classes([]), permission_classes([AllowAny]), throttle_classes([IntakeThrottle]),
        api_view(["GET", "POST"]),
    ):
        fn = deco(fn)
    return fn


def _fields(field_data):
    """Meta: [{name, values:[..]}]  Google: [{column_id, string_value}] -> flat dict (lowercase keys)."""
    out = {}
    for f in field_data or []:
        key = (f.get("name") or f.get("column_id") or "").lower()
        val = f.get("string_value") or (f.get("values") or [""])[0]
        out[key] = val
    return out


def _first(d, *keys):
    for k in keys:
        if d.get(k):
            return d[k]
    return ""


@_public
def meta_webhook(request):
    if request.method == "GET":  # subscription handshake
        ok = (
            conf.META_VERIFY_TOKEN
            and request.GET.get("hub.mode") == "subscribe"
            and hmac.compare_digest(request.GET.get("hub.verify_token", ""), conf.META_VERIFY_TOKEN)
        )
        return HttpResponse(request.GET.get("hub.challenge", ""), status=200) if ok else HttpResponse(status=403)

    if not conf.META_APP_SECRET:
        return HttpResponse(status=503)
    sig = request.headers.get("X-Hub-Signature-256", "")
    expected = "sha256=" + hmac.new(conf.META_APP_SECRET.encode(), request.body, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, expected):
        audit.log(request, "intake.meta_bad_signature")
        return HttpResponse(status=403)

    try:
        payload = json.loads(request.body)
    except ValueError:
        return HttpResponse(status=400)
    src, failed = meta_sync.source(), False
    for entry in payload.get("entry", []):
        for change in entry.get("changes", []):
            if change.get("field") != "leadgen":
                continue
            value = change.get("value") or {}
            lead_id = str(value.get("leadgen_id", ""))
            if not lead_id:
                continue
            # Each lead on its own: one bad lead must not hold back the others in the same delivery.
            try:
                data = meta_sync.fetch_lead(lead_id)
                ingest_lead(source=src, external_id=f"meta:{lead_id}", raw=data,
                            **meta_sync.map_lead(data, fallback_campaign=str(value.get("ad_id") or "")))
            except ValueError as e:  # no usable phone number: retrying will not help
                log.warning("Meta lead %s skipped: %s", lead_id, e)
            except Exception:
                # Answer non-200 so Meta retries; leads already saved are matched on their id and not added twice.
                # The scheduled pull (meta_sync) picks up anything Meta gives up on.
                log.exception("Meta lead %s failed", lead_id)
                failed = True
    if failed:
        return HttpResponse(status=502)
    return HttpResponse("ok")


@_public
def google_webhook(request):
    if request.method != "POST":
        return HttpResponse(status=405)
    try:
        payload = json.loads(request.body)
    except ValueError:
        return HttpResponse(status=400)
    key = str(payload.get("google_key", ""))
    if not conf.GOOGLE_ADS_WEBHOOK_KEY or not hmac.compare_digest(key, conf.GOOGLE_ADS_WEBHOOK_KEY):
        audit.log(request, "intake.google_bad_key")
        return HttpResponse(status=403)
    f = _fields(payload.get("user_column_data"))
    try:
        ingest_lead(
            source=_source("google", "Google Ads"), external_id=f"google:{payload.get('lead_id')}" if payload.get("lead_id") else None,
            raw={k: v for k, v in payload.items() if k != "google_key"},
            name=_first(f, "full_name"), phone=_first(f, "phone_number"), email=f.get("email", ""),
            city=_first(f, "city"), budget=_first(f, "budget"), interest=_first(f, "interest", "property_type", "project"),
            campaign=str(payload.get("campaign_name") or payload.get("campaign_id") or ""),
        )
    except ValueError as e:
        return Response({"error": str(e)}, status=400)
    return HttpResponse("ok")


@_public
def website_webhook(request):
    if request.method != "POST":
        return HttpResponse(status=405)
    token = request.headers.get("X-Source-Token", "")
    src = LeadSource.objects.filter(kind="website", is_active=True, token=token).first() if token else None
    if not src:
        return HttpResponse(status=403)
    d = request.data
    if d.get("website_hp"):  # honeypot field: bots fill it, humans never see it
        return HttpResponse("ok")
    try:
        ingest_lead(
            source=src, name=str(d.get("name", "")), phone=str(d.get("phone", "")), email=str(d.get("email", "")),
            city=str(d.get("city", "")), budget=str(d.get("budget", "")), interest=str(d.get("interest", "")),
            message=str(d.get("message", ""))[:2000],
            campaign=str(d.get("utm_campaign", "")), raw={k: str(v)[:500] for k, v in d.items() if k != "website_hp"},
        )
    except ValueError as e:
        return Response({"error": str(e)}, status=400)
    return Response({"ok": True}, status=201)
