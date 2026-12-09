"""Thin wrapper over the WhatsApp Business Cloud API. The access token never leaves the server:
staff send through our API, so nobody on the team can message customers from outside the audit trail."""
import requests
from django.conf import settings
from core.dynamic import conf


class WhatsAppError(Exception):
    pass


def configured() -> bool:
    return bool(conf.WHATSAPP_TOKEN and conf.WHATSAPP_PHONE_NUMBER_ID)


def _post(payload: dict) -> str:
    if not configured():
        raise WhatsAppError("WhatsApp is not configured")
    url = f"https://graph.facebook.com/{conf.WHATSAPP_API_VERSION}/{conf.WHATSAPP_PHONE_NUMBER_ID}/messages"
    try:
        r = requests.post(url, json={"messaging_product": "whatsapp", **payload},
                          headers={"Authorization": f"Bearer {conf.WHATSAPP_TOKEN}"}, timeout=15)
    except requests.RequestException as e:
        raise WhatsAppError(f"Network error: {e.__class__.__name__}")
    data = r.json() if r.content else {}
    if r.status_code >= 400:
        raise WhatsAppError((data.get("error") or {}).get("message", f"HTTP {r.status_code}")[:280])
    return data["messages"][0]["id"]


def to_wa_number(phone: str) -> str:
    return "".join(c for c in phone if c.isdigit())  # Cloud API wants digits, with country code


def send_text(phone: str, body: str) -> str:
    return _post({"to": to_wa_number(phone), "type": "text", "text": {"body": body, "preview_url": False}})


def send_template(phone: str, name: str, language: str, params: list[str]) -> str:
    tpl = {"name": name, "language": {"code": language}}
    if params:
        tpl["components"] = [{"type": "body", "parameters": [{"type": "text", "text": p or "-"} for p in params]}]
    return _post({"to": to_wa_number(phone), "type": "template", "template": tpl})
