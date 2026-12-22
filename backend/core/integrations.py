"""Admin-only: connect WhatsApp, Meta Lead Ads, Google Ads, S3 and telephony from the UI.
Secrets are stored encrypted, are write-only (never sent back), and every change is audited."""
import re

import requests
from botocore.exceptions import BotoCoreError, ClientError
from rest_framework import serializers
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from accounts.permissions import Perm
from core import audit
from core.crypto import encrypt
from core.dynamic import conf, invalidate
from core.models import IntegrationSetting


def F(key, label, secret=False, help=""):
    return {"key": key, "label": label, "secret": secret, "help": help}


OPTIONAL = {"S3_KMS_KEY_ID", "S3_ENDPOINT_URL", "EXOTEL_SUBDOMAIN", "META_PAGE_ID", "META_API_VERSION"}
GROUPS = [
    {"id": "general", "title": "Public address", "icon": "globe", "fields": [
        F("PUBLIC_API_URL", "Public https address of this platform", False, "e.g. https://leads.cspromoters.in (used to build webhook URLs)")]},
    {"id": "whatsapp", "title": "WhatsApp Business (company number)", "icon": "message", "webhook": "/api/webhooks/whatsapp/", "fields": [
        F("WHATSAPP_TOKEN", "Permanent access token", True, "Meta Business > System users > generate token"),
        F("WHATSAPP_PHONE_NUMBER_ID", "Phone number ID", False, "WhatsApp > API setup"),
        F("WHATSAPP_APP_SECRET", "App secret", True, "App settings > Basic"),
        F("WHATSAPP_VERIFY_TOKEN", "Webhook verify token", True, "Any random string; paste the same one in Meta")]},
    {"id": "meta", "title": "Meta Lead Ads (Facebook / Instagram forms)", "icon": "megaphone", "webhook": "/api/webhooks/meta/", "fields": [
        F("META_APP_SECRET", "App secret", True), F("META_PAGE_ACCESS_TOKEN", "Page access token", True, "Needs the leads_retrieval permission"),
        F("META_VERIFY_TOKEN", "Webhook verify token", True),
        F("META_PAGE_ID", "Page ID (optional)", False, "Leave blank to use the page the token belongs to"),
        F("META_API_VERSION", "Graph API version (optional)", False, "Default v21.0. Use the latest version shown in your Meta app dashboard")]},
    {"id": "google", "title": "Google Ads lead forms", "icon": "search", "webhook": "/api/webhooks/google/", "fields": [
        F("GOOGLE_ADS_WEBHOOK_KEY", "Webhook key", True, "Paste the same key in the Google lead form webhook settings")]},
    {"id": "s3", "title": "Amazon S3 (call recordings)", "icon": "cloud", "fields": [
        F("S3_BUCKET", "Bucket name", False, "Private bucket with all public access blocked"), F("AWS_REGION", "Region", False, "e.g. ap-south-1"),
        F("AWS_ACCESS_KEY_ID", "Access key ID", False, "IAM user limited to this bucket"), F("AWS_SECRET_ACCESS_KEY", "Secret access key", True),
        F("S3_KMS_KEY_ID", "KMS key ID (optional)", False, "Leave blank for AES-256 encryption"),
        F("S3_ENDPOINT_URL", "Custom endpoint (optional)", False, "Only for S3-compatible storage")]},
    {"id": "telephony", "title": "Office-line calling (Exotel)", "icon": "phone", "webhook": "/api/webhooks/telephony/", "fields": [
        F("EXOTEL_SID", "Account SID"), F("EXOTEL_API_KEY", "API key"), F("EXOTEL_API_TOKEN", "API token", True),
        F("EXOTEL_CALLER_ID", "ExoPhone (caller ID)"), F("EXOTEL_SUBDOMAIN", "API host", False, "Default api.exotel.com"),
        F("TELEPHONY_WEBHOOK_SECRET", "Callback secret", True)]},
]
KEYS = {f["key"]: f for g in GROUPS for f in g["fields"]}


def _preview(f):
    v = getattr(conf, f["key"], "") or ""
    if not v:
        return ""
    if f["secret"]:
        return ("••••" + v[-4:]) if len(v) > 8 else "••••"
    return v


@api_view(["GET", "PATCH"])
@permission_classes([Perm("integrations.manage")])
def integrations(request):
    # Always show what is really stored. gunicorn runs several workers, each with its own short-lived copy of
    # the settings (core/dynamic.py), and a Save only refreshes the worker that handled it. Without this, the
    # reload right after a Save could land on another worker and show empty fields and "Not connected".
    invalidate()
    if request.method == "PATCH":
        vals = request.data.get("values")
        if not isinstance(vals, dict):
            raise serializers.ValidationError("values required")
        changed = []
        for k, v in vals.items():
            if k not in KEYS:
                raise serializers.ValidationError(f"Unknown setting {k}")
            if v is None:  # explicit clear
                IntegrationSetting.objects.filter(key=k).delete()
                changed.append(k)
                continue
            v = str(v).strip()
            if not v:
                continue  # blank = keep what is stored
            if len(v) > 600:
                raise serializers.ValidationError(f"{KEYS[k]['label']} is too long")
            IntegrationSetting.objects.update_or_create(key=k, defaults={"value_encrypted": encrypt(v), "updated_by": request.user})
            changed.append(k)
        invalidate()
        audit.log(request, "integrations.changed", None, keys=changed)  # names only, never values
    base = (conf.PUBLIC_API_URL or "").rstrip("/") or "https://YOUR-DOMAIN"
    out = []
    for g in GROUPS:
        fields = [{**f, "set": bool(getattr(conf, f["key"], "")), "source": conf.source(f["key"]), "value": _preview(f)} for f in g["fields"]]
        out.append({"id": g["id"], "title": g["title"], "icon": g["icon"], "fields": fields,
                    "webhook_url": f"{base}{g['webhook']}" if g.get("webhook") else "",
                    "configured": all(f["set"] for f in fields if f["key"] not in OPTIONAL)})
    from leads.models import LeadSource
    sources = list(LeadSource.objects.filter(kind="website").values("id", "name", "token"))
    return Response({"groups": out, "website_sources": sources, "website_url": f"{base}/api/webhooks/website/"})


@api_view(["POST"])
@permission_classes([Perm("integrations.manage")])
def test_connection(request):
    invalidate()  # test what was just saved, not another worker's older copy
    tests = {"whatsapp": _t_whatsapp, "meta": _t_meta, "s3": _t_s3}
    g = request.data.get("group")
    if g not in tests:
        raise serializers.ValidationError("Nothing to test for this connection")
    try:
        ok, msg = True, tests[g]()
    except Exception as e:  # report the reason to the admin, never the secret
        ok, msg = False, str(e)[:300]
    audit.log(request, "integrations.tested", None, group=g, ok=ok)
    return Response({"ok": ok, "message": msg})


def _t_whatsapp():
    if not (conf.WHATSAPP_TOKEN and conf.WHATSAPP_PHONE_NUMBER_ID):
        raise ValueError("Enter the access token and phone number ID first.")
    r = requests.get(f"https://graph.facebook.com/{conf.WHATSAPP_API_VERSION}/{conf.WHATSAPP_PHONE_NUMBER_ID}",
                     params={"fields": "display_phone_number,verified_name,quality_rating"},
                     headers={"Authorization": f"Bearer {conf.WHATSAPP_TOKEN}"}, timeout=10)
    d = r.json()
    if r.status_code != 200:
        raise ValueError(d.get("error", {}).get("message", f"Meta returned {r.status_code}"))
    return f"Connected to {d.get('verified_name', 'your business')} ({d.get('display_phone_number', '')}). Quality: {d.get('quality_rating', 'n/a')}."


def _t_meta():
    from leads import meta_sync
    if not meta_sync.configured():
        raise ValueError("Enter the page access token first.")
    try:
        return meta_sync.status_text()
    except meta_sync.MetaError as e:
        raise ValueError(str(e))


def _xml(text, tag):
    m = re.search(rf"<{tag}>(.*?)</{tag}>", text or "", re.S)
    return m.group(1).strip() if m else ""


def _t_s3():
    """Does what a phone does, end to end: upload a tiny file, check it arrived, play it back.
    A pass here means call recordings will really be saved, not just that the bucket can be listed."""
    from recordings import storage
    if not conf.S3_BUCKET:
        raise ValueError("Enter the bucket name first.")
    try:
        storage.s3().head_bucket(Bucket=conf.S3_BUCKET)
        storage.s3().list_objects_v2(Bucket=conf.S3_BUCKET, MaxKeys=1)
    except (ClientError, BotoCoreError) as e:
        raise ValueError(f"Cannot open the bucket. {storage.explain(e)}")
    key, payload = "recordings/_connection-test.m4a", b"cs-leads connection test"  # inside recordings/, which the IAM policy allows
    try:
        post = storage.presign_upload(key, "audio/mp4")
        r = requests.post(post["url"], data=post["fields"], files={"file": ("test.m4a", payload, "audio/mp4")}, timeout=20)
    except (ClientError, BotoCoreError) as e:
        raise ValueError(f"Could not prepare an upload. {storage.explain(e)}")
    except requests.RequestException as e:
        raise ValueError(f"The test upload could not reach storage ({type(e).__name__}). Check the region and the custom endpoint.")
    if r.status_code >= 300:
        code = _xml(r.text, "Code")
        more = "" if code in storage._REASONS else f" {_xml(r.text, 'Message')[:120]}"
        raise ValueError(f"Storage refused the test upload. {storage.reason(code)}{more}")
    try:
        storage.head(key)
    except (ClientError, BotoCoreError) as e:
        raise ValueError(f"The test file was uploaded but the server cannot read it back. {storage.explain(e)}")
    try:
        got = requests.get(storage.presign_download(key, "audio/mp4"), timeout=20)
    except (ClientError, BotoCoreError, requests.RequestException) as e:
        raise ValueError(f"The test file was stored but could not be played back ({type(e).__name__}).")
    if got.status_code != 200 or got.content != payload:
        raise ValueError(f"The test file was stored but could not be played back (HTTP {got.status_code}). {storage.reason(_xml(got.text, 'Code'))}")
    return f"Storage works: a test file was uploaded, checked and played back. Phone recordings will be saved in {conf.S3_BUCKET}."


# ---------------------------------------------------------------- Meta Lead Ads pull

def _meta_state():
    from leads.models import MetaSync
    s = MetaSync.get()
    return {"last_run_at": s.last_run_at, "last_finished_at": s.last_finished_at, "covered_until": s.covered_until,
            "pending": bool(s.resume), "stats": s.last_stats, "error": s.last_error}


@api_view(["GET", "POST"])
@permission_classes([Perm("integrations.manage")])
def meta_sync_view(request):
    """GET: where the pull got to. POST {full: bool}: pull now (stops after ~40 s; press again to carry on)."""
    from leads import meta_sync
    if request.method == "POST":
        invalidate()
        full = bool(request.data.get("full"))
        try:
            stats = meta_sync.sync(full=full, budget=40, trigger="manual")
        except meta_sync.MetaError as e:
            audit.log(request, "integrations.meta_sync", None, full=full, ok=False)
            return Response({"detail": str(e)}, status=400)
        if stats.get("busy"):
            return Response({"detail": "A pull is already running. Try again in a minute."}, status=409)
        audit.log(request, "integrations.meta_sync", None, full=full, ok=True, created=stats.get("created"))
        return Response({"ok": True, "state": _meta_state()})
    return Response(_meta_state())


@api_view(["POST"])
@permission_classes([Perm("integrations.manage")])
def meta_subscribe_view(request):
    from leads import meta_sync
    invalidate()
    try:
        msg, ok = meta_sync.subscribe_page(), True
    except meta_sync.MetaError as e:
        msg, ok = str(e), False
    audit.log(request, "integrations.meta_subscribe", None, ok=ok)
    return Response({"ok": True, "message": msg} if ok else {"detail": msg}, status=200 if ok else 400)
