import uuid

from django.conf import settings
from django.db import models


class CallLog(models.Model):
    """One telephony call placed through the office line (the provider's call id is unique)."""

    lead = models.ForeignKey("leads.Lead", on_delete=models.PROTECT, related_name="calls")
    agent = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="calls")
    provider_sid = models.CharField(max_length=80, unique=True)
    status = models.CharField(max_length=24, default="initiated")
    duration_seconds = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    processed = models.BooleanField(default=False)


class Recording(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Awaiting upload"
        UPLOADED = "uploaded", "Uploaded"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    lead = models.ForeignKey("leads.Lead", on_delete=models.PROTECT, related_name="recordings")
    agent = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="recordings")
    s3_key = models.CharField(max_length=300, unique=True)
    content_type = models.CharField(max_length=40)
    size_bytes = models.BigIntegerField(default=0)
    duration_seconds = models.PositiveIntegerField(default=0)
    started_at = models.DateTimeField()
    direction = models.CharField(max_length=8, default="outgoing")
    consent_announced = models.BooleanField(default=False, help_text="Customer was told the call is recorded")
    source = models.CharField(max_length=10, default="app", help_text="app (live) or manual (picked from phone)")
    etag = models.CharField(max_length=80, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-started_at"]
