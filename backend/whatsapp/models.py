from django.conf import settings
from django.db import models


class WhatsAppTemplate(models.Model):
    """Registry of message templates that are APPROVED in Meta Business Manager.
    Template messages are the only way to start a conversation or write after the 24h window."""

    class Purpose(models.TextChoices):
        WELCOME = "welcome", "Welcome / campaign"
        NUDGE = "nudge", "Follow-up nudge"
        GENERAL = "general", "General"

    name = models.CharField(max_length=100, help_text="Exact template name in Meta Business Manager")
    language = models.CharField(max_length=10, default="en")
    label = models.CharField(max_length=100, blank=True, help_text="Friendly name shown to staff")
    body = models.TextField(help_text="Preview text, use {{1}}, {{2}} for variables (as approved by Meta)")
    variables = models.JSONField(default=list, blank=True,
                                 help_text="Lead fields filling {{1}}, {{2}}…  Options: name, first_name, campaign, interest, city, agent")
    purpose = models.CharField(max_length=10, choices=Purpose.choices, default=Purpose.GENERAL)
    is_active = models.BooleanField(default=True)

    class Meta:
        unique_together = ("name", "language")
        ordering = ["label", "name"]

    def __str__(self):
        return self.label or self.name


class WhatsAppMessage(models.Model):
    """Every message through the single company number. Immutable audit trail of who said what."""

    class Direction(models.TextChoices):
        IN = "in", "Inbound"
        OUT = "out", "Outbound"

    class Channel(models.TextChoices):
        CLOUD = "cloud", "Company number"
        PERSONAL = "personal", "Agent's own WhatsApp"

    class State(models.TextChoices):
        RECEIVED = "received", "Received"
        QUEUED = "queued", "Queued"
        SENT = "sent", "Sent"
        DELIVERED = "delivered", "Delivered"
        READ = "read", "Read"
        FAILED = "failed", "Failed"

    lead = models.ForeignKey("leads.Lead", on_delete=models.PROTECT, related_name="wa_messages")
    direction = models.CharField(max_length=3, choices=Direction.choices)
    channel = models.CharField(max_length=8, choices=Channel.choices, default=Channel.CLOUD,
                               help_text="personal = sent from the agent's own phone; logged here, delivery not tracked")
    wa_id = models.CharField(max_length=120, unique=True, null=True, blank=True)
    kind = models.CharField(max_length=12, default="text")  # text | template | image | audio | document | other
    body = models.TextField(blank=True)
    template_name = models.CharField(max_length=100, blank=True)
    state = models.CharField(max_length=10, choices=State.choices, default=State.QUEUED)
    error = models.CharField(max_length=300, blank=True)
    sent_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
                                help_text="Staff member who sent it (null = automation or customer)")
    automated = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["created_at"]


class QuickMessage(models.Model):
    """Ready-made texts agents send from their own WhatsApp. No Meta approval needed.
    Placeholders: {name} {first_name} {project} {agent} {agent_phone} {link}"""

    title = models.CharField(max_length=80)
    body = models.TextField(max_length=1500)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["title"]

    def __str__(self):
        return self.title
