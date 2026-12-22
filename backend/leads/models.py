import secrets

from django.conf import settings
from django.db import models


def normalize_phone(raw: str) -> str:
    """Keep digits; Indian 10-digit numbers (optionally with 91/0 prefix) become +91XXXXXXXXXX."""
    digits = "".join(c for c in (raw or "") if c.isdigit())
    if len(digits) >= 10:
        last10 = digits[-10:]
        if len(digits) == 10 or digits[:-10] in ("91", "0", "091"):
            return "+91" + last10
    return ("+" + digits) if digits else ""


class LeadSource(models.Model):
    class Kind(models.TextChoices):
        META = "meta", "Meta Lead Ads"
        GOOGLE = "google", "Google Ads"
        WEBSITE = "website", "Website form"
        MANUAL = "manual", "Manual"

    name = models.CharField(max_length=80, unique=True)
    kind = models.CharField(max_length=10, choices=Kind.choices)
    token = models.CharField(max_length=64, unique=True, default=secrets.token_urlsafe)
    is_active = models.BooleanField(default=True)

    def __str__(self):
        return self.name


class Lead(models.Model):
    class Status(models.TextChoices):
        NEW = "new", "New"
        CONTACTED = "contacted", "Contacted"
        INTERESTED = "interested", "Interested"
        SITE_VISIT = "site_visit", "Site visit scheduled"
        NEGOTIATION = "negotiation", "Negotiation"
        WON = "won", "Won"
        LOST = "lost", "Lost"
        UNREACHABLE = "unreachable", "Unreachable"

    CLOSED = ("won", "lost")

    name = models.CharField(max_length=160, blank=True)
    phone = models.CharField(max_length=24, db_index=True)
    email = models.EmailField(blank=True)
    city = models.CharField(max_length=80, blank=True)
    budget = models.CharField(max_length=80, blank=True)
    interest = models.CharField(max_length=160, blank=True, help_text="Project / property type")
    message = models.TextField(blank=True)

    source = models.ForeignKey(LeadSource, null=True, blank=True, on_delete=models.SET_NULL, related_name="leads")
    project = models.ForeignKey("projects.Project", null=True, blank=True, on_delete=models.SET_NULL, related_name="leads")
    campaign = models.CharField(max_length=160, blank=True)
    external_id = models.CharField(max_length=80, unique=True, null=True, blank=True)
    raw_payload = models.JSONField(default=dict, blank=True)

    status = models.CharField(max_length=12, choices=Status.choices, default=Status.NEW, db_index=True)
    assigned_to = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="leads"
    )
    next_followup_at = models.DateTimeField(null=True, blank=True, db_index=True)
    # ownership / performance tracking
    assigned_at = models.DateTimeField(null=True, blank=True)
    first_contact_at = models.DateTimeField(null=True, blank=True, help_text="First action by the owning agent")
    won_at = models.DateTimeField(null=True, blank=True, db_index=True)
    deal_value = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    nudged_at = models.DateTimeField(null=True, blank=True)
    # WhatsApp state
    last_inbound_at = models.DateTimeField(null=True, blank=True, help_text="Last WhatsApp message FROM the customer")
    wa_unread = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.name or 'Unknown'} ({self.phone})"


class Activity(models.Model):
    class Kind(models.TextChoices):
        NOTE = "note", "Note"
        CALL = "call", "Call"
        STATUS = "status", "Status change"
        ASSIGN = "assign", "Assignment"
        SYSTEM = "system", "System"
        WHATSAPP = "whatsapp", "WhatsApp"

    lead = models.ForeignKey(Lead, on_delete=models.CASCADE, related_name="activities")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    kind = models.CharField(max_length=10, choices=Kind.choices, default=Kind.NOTE)
    body = models.TextField(blank=True)
    status_after = models.CharField(max_length=12, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]


class FollowUp(models.Model):
    class Kind(models.TextChoices):
        CALL = "call", "Call back"
        SITE_VISIT = "site_visit", "Site visit"
        MEETING = "meeting", "Meeting"
        WHATSAPP = "whatsapp", "WhatsApp"
        OTHER = "other", "Other"

    class Outcome(models.TextChoices):
        CONNECTED = "connected", "Spoke to the customer"
        NO_ANSWER = "no_answer", "No answer"
        INTERESTED = "interested", "Interested"
        VISIT_DONE = "visit_done", "Site visit done"
        NOT_INTERESTED = "not_interested", "Not interested"
        RESCHEDULED = "rescheduled", "Customer asked to call later"
        OTHER = "other", "Other"

    lead = models.ForeignKey(Lead, on_delete=models.CASCADE, related_name="followups")
    agent = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="followups")
    kind = models.CharField(max_length=10, choices=Kind.choices, default=Kind.CALL)
    due_at = models.DateTimeField(db_index=True)
    note = models.CharField(max_length=300, blank=True)
    done = models.BooleanField(default=False)
    done_at = models.DateTimeField(null=True, blank=True)
    outcome = models.CharField(max_length=14, choices=Outcome.choices, blank=True)
    outcome_note = models.CharField(max_length=300, blank=True)
    early_reminded_at = models.DateTimeField(null=True, blank=True, help_text="'Due in 15 minutes' alert sent")
    reminded_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["due_at"]


class ExternalRef(models.Model):
    """A provider lead id (e.g. "meta:123") that was folded into an existing lead as a repeat enquiry.
    Lead.external_id holds only the first id, so this stops a re-sync or a webhook retry logging the same
    enquiry again."""
    external_id = models.CharField(max_length=80, unique=True)
    lead = models.ForeignKey(Lead, on_delete=models.CASCADE, related_name="external_refs")
    created_at = models.DateTimeField(auto_now_add=True)


class MetaSync(models.Model):
    """Single row (pk=1): where the Meta Lead Ads pull got to. A pull stops after a time budget (a web request
    or poll must not hang) and saves `resume`; the next run carries on from there."""
    last_run_at = models.DateTimeField(null=True, blank=True)
    last_finished_at = models.DateTimeField(null=True, blank=True, help_text="When the last complete pass ended")
    covered_until = models.DateTimeField(null=True, blank=True, help_text="Every lead created before this has been pulled")
    resume = models.JSONField(default=dict, blank=True)
    last_stats = models.JSONField(default=dict, blank=True)
    last_error = models.CharField(max_length=300, blank=True)
    locked_until = models.DateTimeField(null=True, blank=True)

    @classmethod
    def get(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj


def mask_phone(p: str) -> str:
    return (p[:3] + "•" * max(0, len(p) - 7) + p[-4:]) if len(p) > 7 else "••••"
