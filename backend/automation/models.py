from django.conf import settings
from django.db import models


class AutomationSettings(models.Model):
    """Single row (pk=1) controlling how leads are distributed and what is automated."""

    class Mode(models.TextChoices):
        AUTO = "auto", "Auto-assign (least busy agent)"
        CLAIM = "claim", "Claim pool (first agent to take it)"

    assignment_mode = models.CharField(max_length=6, choices=Mode.choices, default=Mode.CLAIM)
    claim_timeout_minutes = models.PositiveIntegerField(default=10, help_text="Unclaimed leads are auto-assigned after this")

    welcome_enabled = models.BooleanField(default=False)
    welcome_template = models.ForeignKey("whatsapp.WhatsAppTemplate", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    nudge_enabled = models.BooleanField(default=False)
    nudge_after_days = models.PositiveIntegerField(default=2)
    nudge_template = models.ForeignKey("whatsapp.WhatsAppTemplate", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    sla_minutes = models.PositiveIntegerField(default=15, help_text="Agent must make first contact within this time")
    followup_reminders = models.BooleanField(default=True)
    require_next_followup = models.BooleanField(default=False, help_text="Closing a follow-up on an open lead needs the next one")
    last_cycle_at = models.DateTimeField(null=True, blank=True, help_text="When the time-based automations last ran")
    mask_phone_for_agents = models.BooleanField(default=True, help_text="Agents never see customer numbers; calls & WhatsApp go through the company lines")

    @classmethod
    def get(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj


class CampaignRule(models.Model):
    """If a lead's campaign/source contains `keyword`, send this welcome template instead of the default."""

    keyword = models.CharField(max_length=100, help_text="Matched case-insensitively against campaign name")
    template = models.ForeignKey("whatsapp.WhatsAppTemplate", on_delete=models.CASCADE, related_name="+")
    is_active = models.BooleanField(default=True)

    def __str__(self):
        return f"{self.keyword} → {self.template}"


class IncentivePlan(models.Model):
    """Single row (pk=1). Used to estimate each agent's incentive from their results."""

    per_won = models.DecimalField(max_digits=10, decimal_places=2, default=0, help_text="Flat amount per converted lead")
    per_site_visit = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    percent_of_deal = models.DecimalField(max_digits=5, decimal_places=2, default=0, help_text="% of deal value won")
    bonus_wins_threshold = models.PositiveIntegerField(default=0, help_text="0 = no bonus")
    bonus_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0)

    @classmethod
    def get(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj


class Notification(models.Model):
    class Kind(models.TextChoices):
        NEW_LEAD = "new_lead", "New lead"
        CLAIMED = "claimed", "Lead claimed"
        MESSAGE = "message", "WhatsApp message"
        SLA = "sla", "SLA breach"
        FOLLOWUP = "followup", "Follow-up due"
        STALE = "stale", "Stale lead"
        SYSTEM = "system", "System"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notifications")
    kind = models.CharField(max_length=10, choices=Kind.choices)
    title = models.CharField(max_length=160)
    body = models.CharField(max_length=300, blank=True)
    lead = models.ForeignKey("leads.Lead", null=True, blank=True, on_delete=models.CASCADE, related_name="+")
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-id"]
        indexes = [models.Index(fields=["user", "is_read"])]
