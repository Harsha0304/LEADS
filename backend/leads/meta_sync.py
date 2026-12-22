"""Meta Lead Ads (Facebook / Instagram instant forms).

Two ways in, one mapping:
- the webhook (leads/webhooks.py) gets each new lead within seconds;
- the pull below lists every lead form on the page and fetches its leads, so leads from before the webhook
  was set up, or from any time it was down, are brought in too. It runs from Integrations ("Sync now",
  "Pull full history") and by itself every META_SYNC_MINUTES from the automation cycle.

The pull never stores the access token: Meta's "next page" links contain it, so only the `after` cursor is
kept in MetaSync.resume. Leads are matched on "meta:<lead id>", the same id the webhook and the CSV import
use, so nothing is ever added twice.
"""
import json
import logging
import time
from datetime import timedelta

import requests
from django.db.models import Q
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from core.dynamic import conf

from .models import Lead, LeadSource, MetaSync
from .services import ingest_lead

log = logging.getLogger(__name__)

LEAD_FIELDS = "id,created_time,field_data,campaign_name,ad_name,adset_name,form_id,platform,is_organic"
OVERLAP = timedelta(hours=1)     # each incremental pull re-reads the last hour, in case Meta was slow to list a lead
FRESH = timedelta(hours=24)      # leads newer than this get the normal alerts / WhatsApp welcome; older ones arrive quietly
PAGE_SIZE = 100

# Meta field name -> our field. Standard questions use these names; custom questions use the question text.
STANDARD = {
    "name": ("full_name", "name"),
    "phone": ("phone_number", "phone", "mobile_number", "whatsapp_number"),
    "email": ("email", "work_email"),
    "city": ("city",),
    "budget": ("budget",),
    "interest": ("interest", "property_type"),
}
CONTAINS = {"budget": "budget", "city": "city", "interest": "project"}  # "what_is_your_budget?" -> budget


class MetaError(Exception):
    """Meta refused or could not be reached; the message is safe to show an admin (never contains the token)."""


def configured() -> bool:
    return bool(conf.META_PAGE_ACCESS_TOKEN)


def graph() -> str:
    return f"https://graph.facebook.com/{conf.META_API_VERSION or 'v21.0'}"


def source() -> LeadSource:
    src, _ = LeadSource.objects.get_or_create(name="Meta Lead Ads", defaults={"kind": "meta"})
    return src


def _call(method, path, **params):
    params["access_token"] = conf.META_PAGE_ACCESS_TOKEN
    try:
        if method == "GET":
            r = requests.get(f"{graph()}/{path}", params=params, timeout=20)
        else:
            r = requests.post(f"{graph()}/{path}", data=params, timeout=20)
    except requests.RequestException as e:
        raise MetaError(f"Could not reach Meta ({type(e).__name__}).") from e
    try:
        d = r.json()
    except ValueError:
        d = {}
    if r.status_code != 200:
        raise MetaError((d.get("error") or {}).get("message") or f"Meta returned {r.status_code}")
    return d


def get(path, **params):
    return _call("GET", path, **params)


def fetch_lead(leadgen_id: str) -> dict:
    return get(str(leadgen_id), fields=LEAD_FIELDS)


def page_id() -> str:
    """The page the token belongs to (a page access token's /me is the page). META_PAGE_ID overrides it."""
    return conf.META_PAGE_ID or str(get("me", fields="id")["id"])


def list_forms(pid: str) -> list[dict]:
    forms, after = [], None
    while True:
        d = get(f"{pid}/leadgen_forms", fields="id,name,status", limit=PAGE_SIZE, **({"after": after} if after else {}))
        forms += [{"id": str(f["id"]), "name": f.get("name", "")} for f in d.get("data", [])]
        after = _next_cursor(d)
        if not after:
            return forms


def _next_cursor(d):
    paging = d.get("paging") or {}
    return (paging.get("cursors") or {}).get("after") if paging.get("next") else None


# ---------------------------------------------------------------- mapping

def _label(key: str) -> str:
    return key.replace("_", " ").strip(" ?").capitalize()


def map_lead(data: dict, form_name: str = "", fallback_campaign: str = "") -> dict:
    """Meta lead -> ingest_lead() keyword arguments. Answers we have no column for go into the message, so the
    agent sees every question the customer answered."""
    answers = {}
    for f in data.get("field_data") or []:
        key = (f.get("name") or "").strip().lower()
        vals = [str(v).strip() for v in (f.get("values") or []) if str(v).strip()]
        if key and vals:
            answers[key] = ", ".join(vals)
    used = set()

    def take(keys):
        for k in keys:
            if answers.get(k):
                used.add(k)
                return answers[k]
        return ""

    out = {field: take(keys) for field, keys in STANDARD.items()}
    if not out["name"]:
        out["name"] = " ".join(x for x in (take(["first_name"]), take(["last_name"])) if x)
    for field, word in CONTAINS.items():
        if not out[field]:
            out[field] = take([k for k in answers if word in k and k not in used])
    extra = [f"{_label(k)}: {v}" for k, v in answers.items() if k not in used]
    out["message"] = ("Form answers:\n" + "\n".join(extra))[:2000] if extra else ""
    out["campaign"] = str(data.get("campaign_name") or data.get("ad_name") or form_name or fallback_campaign or "")
    return out


# ---------------------------------------------------------------- pull

def _blank_stats():
    return {"forms": 0, "fetched": 0, "created": 0, "quiet": 0, "existing": 0, "skipped": 0}


def sync(full: bool = False, budget: float = 40, trigger: str = "manual") -> dict:
    """Pull leads from every lead form. Stops after `budget` seconds and saves where it got to; the next call
    carries on. full=True starts a fresh pass over all history (otherwise: since the last complete pass)."""
    if not configured():
        raise MetaError("Enter the page access token first.")
    now = timezone.now()
    MetaSync.get()
    # one pull at a time across gunicorn workers and the automation worker
    won = MetaSync.objects.filter(pk=1).filter(Q(locked_until__isnull=True) | Q(locked_until__lt=now)) \
        .update(locked_until=now + timedelta(seconds=budget + 120))
    if not won:
        return {"busy": True}
    state = MetaSync.get()
    res = None if full else (state.resume or None)
    quiet_ids = []
    try:
        if not res:
            since = None if full or not state.covered_until else state.covered_until - OVERLAP
            res = {"started_at": now.isoformat(), "since": since.isoformat() if since else None,
                   "forms": list_forms(page_id()), "i": 0, "after": None, "stats": _blank_stats()}
        stats, src, deadline = res["stats"], source(), time.monotonic() + budget
        since = parse_datetime(res["since"]) if res["since"] else None
        while res["i"] < len(res["forms"]):
            form = res["forms"][res["i"]]
            params = {"fields": LEAD_FIELDS, "limit": PAGE_SIZE}
            if since:
                params["filtering"] = json.dumps([{"field": "time_created", "operator": "GREATER_THAN", "value": int(since.timestamp())}])
            if res["after"]:
                params["after"] = res["after"]
            d = get(f"{form['id']}/leads", **params)
            for item in d.get("data", []):
                _ingest(item, form, src, now, stats, quiet_ids)
            res["after"] = _next_cursor(d)
            if not res["after"]:
                res["i"] += 1
                stats["forms"] += 1
            if time.monotonic() > deadline:
                break
        done = res["i"] >= len(res["forms"])
        if done:
            state.covered_until = parse_datetime(res["started_at"])
            state.last_finished_at = timezone.now()
            state.resume = {}
        else:
            state.resume = res
        state.last_stats = {**stats, "done": done, "total_forms": len(res["forms"]), "trigger": trigger, "full": res["since"] is None}
        state.last_error = ""
        return state.last_stats
    except MetaError as e:
        state.last_error = str(e)[:300]
        if res and res.get("forms"):
            state.resume = res  # keep the progress; the next run retries the page that failed
        raise
    finally:
        state.last_run_at = now
        state.locked_until = None
        state.save()
        _announce(quiet_ids)


def _ingest(item, form, src, now, stats, quiet_ids):
    lead_id = str(item.get("id") or "")
    if not lead_id:
        return
    created = parse_datetime(item.get("created_time") or "")
    fresh = bool(created and created > now - FRESH)
    try:
        lead, is_new = ingest_lead(source=src, external_id=f"meta:{lead_id}", raw=item, notify=fresh,
                                   **map_lead(item, form_name=form.get("name", "")))
    except ValueError:  # no usable phone number on the form
        stats["skipped"] += 1
        return
    stats["fetched"] += 1
    if not is_new:
        stats["existing"] += 1
        return
    stats["created"] += 1
    if not fresh:
        stats["quiet"] += 1
        quiet_ids.append(lead.pk)


def _announce(quiet_ids):
    """Older leads arrive without one alert each; send one summary instead (like the CSV import)."""
    if not quiet_ids:
        return
    from automation import notify as nt
    n = len(quiet_ids)
    title = f"{n} earlier Meta lead{'s' if n != 1 else ''} brought in"
    pooled = Lead.objects.filter(pk__in=quiet_ids, assigned_to__isnull=True).count()
    if pooled:
        nt.notify(nt.active_agents(), "new_lead", title, f"{pooled} waiting in New leads. Claim them.")
    nt.notify(nt.active_managers(), "system", title, "From the Meta Lead Ads sync")


def maybe_sync(budget: float = 20) -> dict | None:
    """Called from the automation cycle: carry on an unfinished pull, or start one every META_SYNC_MINUTES."""
    if not configured():
        return None
    state = MetaSync.get()
    try:
        every = timedelta(minutes=max(5, int(conf.META_SYNC_MINUTES or 15)))
    except (TypeError, ValueError):
        every = timedelta(minutes=15)
    if not state.resume and state.last_run_at and state.last_run_at > timezone.now() - every:
        return None
    try:
        return sync(budget=budget, trigger="auto")
    except MetaError as e:
        log.warning("Meta sync failed: %s", e)
        return None


def subscribe_page() -> str:
    """Subscribe the page to the app's leadgen webhook (the step people most often miss)."""
    pid = page_id()
    d = _call("POST", f"{pid}/subscribed_apps", subscribed_fields="leadgen")
    if not d.get("success"):
        raise MetaError("Meta did not confirm the subscription.")
    return "The page now sends new leads to this platform the moment they are submitted."


def status_text() -> str:
    """For Test connection: token, page, forms, permission to read leads, webhook subscription."""
    me = get("me", fields="id,name")
    pid = conf.META_PAGE_ID or str(me["id"])
    forms = list_forms(pid)
    parts = [f"Token is valid for {me.get('name', 'your page')}.", f"{len(forms)} lead form{'s' if len(forms) != 1 else ''} found."]
    if forms:
        get(f"{forms[0]['id']}/leads", fields="id", limit=1)  # raises without leads_retrieval
        parts.append("Reading leads is allowed.")
    apps = get(f"{pid}/subscribed_apps").get("data", [])
    subscribed = any("leadgen" in (a.get("subscribed_fields") or []) for a in apps)
    parts.append("Page is subscribed to new leads." if subscribed else "Page is NOT subscribed to new leads yet: press \"Subscribe page\".")
    return " ".join(parts)
