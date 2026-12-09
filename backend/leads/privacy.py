"""Fraud control: when enabled, agents never see a customer's real phone number. They call through the
office line and message through the shared WhatsApp number, so leads can't be taken off-platform."""
from automation.models import AutomationSettings

from .models import mask_phone


class PhonePolicy:
    """Resolve once per request."""

    def __init__(self, request):
        u = getattr(request, "user", None)
        self.masked = bool(u and u.is_authenticated and not u.can("leads.view_phone") and AutomationSettings.get().mask_phone_for_agents)

    def phone(self, p: str) -> str:
        return mask_phone(p) if self.masked else p


def policy(request) -> PhonePolicy:
    if not hasattr(request, "_phone_policy"):
        request._phone_policy = PhonePolicy(request)
    return request._phone_policy
