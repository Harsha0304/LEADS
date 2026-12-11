"""Projects (layouts / plots / apartments being sold), their brochures and price lists, and the links agents
send to customers. Files live in the private S3 bucket under documents/; customers only ever get a short link
on this site, which counts the open and then hands out a fresh, short-lived S3 link."""
import secrets
import uuid

from django.conf import settings
from django.db import models


class Project(models.Model):
    class Status(models.TextChoices):
        UPCOMING = "upcoming", "Upcoming"
        SELLING = "selling", "Now selling"
        SOLD_OUT = "sold_out", "Sold out"

    name = models.CharField(max_length=120, unique=True)
    location = models.CharField(max_length=160, blank=True)
    map_url = models.URLField(blank=True)
    price_range = models.CharField(max_length=80, blank=True, help_text="e.g. ₹18–35 lakh")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.SELLING)
    description = models.TextField(blank=True, help_text="Short details agents can read out or paste: size, approvals, amenities")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-is_active", "name"]

    def __str__(self):
        return self.name


class ProjectDocument(models.Model):
    class Kind(models.TextChoices):
        BROCHURE = "brochure", "Brochure"
        PRICE_LIST = "price_list", "Price list"
        PLAN = "plan", "Floor / plot plan"
        LAYOUT = "layout", "Layout / site map"
        PHOTO = "photo", "Photo"
        OTHER = "other", "Other"

    class Status(models.TextChoices):
        PENDING = "pending", "Uploading"
        READY = "ready", "Ready"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="documents")
    title = models.CharField(max_length=120)
    kind = models.CharField(max_length=10, choices=Kind.choices, default=Kind.BROCHURE)
    s3_key = models.CharField(max_length=300, unique=True)
    filename = models.CharField(max_length=160)
    content_type = models.CharField(max_length=80)
    size_bytes = models.BigIntegerField(default=0)
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.PENDING)
    is_active = models.BooleanField(default=True, help_text="Off = hidden and existing links stop working")
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["project", "kind", "title"]

    def __str__(self):
        return f"{self.project} · {self.title}"


def _token():
    return secrets.token_urlsafe(9)  # 12 characters: short enough for WhatsApp, impossible to guess


class DocumentShare(models.Model):
    """One document sent to one customer. The link is unique per send, so every open is attributed."""

    token = models.CharField(max_length=24, unique=True, default=_token)
    document = models.ForeignKey(ProjectDocument, on_delete=models.CASCADE, related_name="shares")
    lead = models.ForeignKey("leads.Lead", on_delete=models.CASCADE, related_name="shares")
    shared_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    is_active = models.BooleanField(default=True)
    opened_count = models.PositiveIntegerField(default=0)
    first_opened_at = models.DateTimeField(null=True, blank=True)
    last_opened_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
