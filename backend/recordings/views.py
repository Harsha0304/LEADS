import mimetypes
import uuid

from botocore.exceptions import ClientError
from django.conf import settings
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from rest_framework.exceptions import PermissionDenied
from rest_framework import serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.throttling import UserRateThrottle

from core import audit
from leads.models import Activity, Lead
from leads.privacy import policy
from leads.services import touch_contact

from . import storage
from .models import Recording

EXT = {"audio/mp4": "m4a", "audio/m4a": "m4a", "audio/x-m4a": "m4a", "audio/aac": "aac", "audio/mpeg": "mp3",
       "audio/wav": "wav", "audio/x-wav": "wav", "audio/ogg": "ogg", "audio/webm": "webm", "audio/3gpp": "3gp"}


class RecordingUrlThrottle(UserRateThrottle):
    scope = "recording_url"


class RecordingSerializer(serializers.ModelSerializer):
    agent_name = serializers.CharField(source="agent.name", read_only=True)
    lead_name = serializers.SerializerMethodField()
    lead_phone = serializers.CharField(source="lead.phone", read_only=True)

    def get_lead_name(self, obj):
        return obj.lead.name or policy(self.context["request"]).phone(obj.lead.phone)

    def to_representation(self, obj):
        d = super().to_representation(obj)
        d["lead_phone"] = policy(self.context["request"]).phone(obj.lead.phone)
        return d

    class Meta:
        model = Recording
        fields = ["id", "lead", "lead_name", "lead_phone", "agent", "agent_name", "content_type", "size_bytes", "duration_seconds",
                  "started_at", "direction", "consent_announced", "source", "status", "created_at"]


class RecordingViewSet(viewsets.ReadOnlyModelViewSet):
    """No update/delete endpoints on purpose: recordings are evidence.
    Retention/expiry is handled by S3 lifecycle + Object Lock, not by the app."""

    serializer_class = RecordingSerializer
    filterset_fields = ["lead", "agent"]
    ordering_fields = ["started_at"]

    def get_queryset(self):
        qs = Recording.objects.filter(status=Recording.Status.UPLOADED).select_related("agent", "lead")
        u = self.request.user
        return qs if u.can("recordings.view_all") else qs.filter(lead__assigned_to=u)

    @action(detail=False, methods=["post"])
    def init(self, request):
        d = request.data
        try:
            lead = Lead.objects.get(pk=d.get("lead"))
        except (Lead.DoesNotExist, ValueError, TypeError):
            raise serializers.ValidationError({"lead": "Unknown lead"})
        if not request.user.can("calls.sim_record"):
            raise PermissionDenied("Your role cannot upload app recordings")
        if not request.user.can("leads.view_all") and lead.assigned_to_id != request.user.id:
            raise serializers.ValidationError({"lead": "Unknown lead"})  # don't reveal existence
        ctype = str(d.get("content_type", "")).lower()
        if ctype not in settings.ALLOWED_AUDIO_TYPES:
            raise serializers.ValidationError({"content_type": "Unsupported audio type"})
        started = parse_datetime(str(d.get("started_at", ""))) or timezone.now()
        try:
            duration = max(0, int(d.get("duration_seconds") or 0))
        except (TypeError, ValueError):
            duration = 0
        rid = uuid.uuid4()
        key = f"recordings/{started:%Y/%m}/lead-{lead.pk}/{rid}.{EXT[ctype]}"
        rec = Recording.objects.create(
            id=rid, lead=lead, agent=request.user, s3_key=key, content_type=ctype,
            started_at=started, duration_seconds=duration,
            direction="incoming" if d.get("direction") == "incoming" else "outgoing",
            consent_announced=bool(d.get("consent_announced")),
            source="manual" if d.get("source") == "manual" else "app",
        )
        post = storage.presign_upload(key, ctype)
        return Response({"id": str(rec.id), "upload": post}, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["post"], url_path="complete")
    def complete(self, request, pk=None):
        # Only the uploader may finalise their own pending recording.
        try:
            rec = Recording.objects.get(pk=pk, agent=request.user)
        except Recording.DoesNotExist:
            return Response(status=status.HTTP_404_NOT_FOUND)
        if rec.status == Recording.Status.UPLOADED:
            return Response(RecordingSerializer(rec, context={"request": request}).data)
        try:
            meta = storage.head(rec.s3_key)
        except ClientError:
            raise serializers.ValidationError("File not found in storage; upload did not finish")
        size = meta["ContentLength"]
        if size <= 0 or size > settings.RECORDING_MAX_BYTES:
            raise serializers.ValidationError("Invalid file size")
        rec.size_bytes, rec.etag, rec.status = size, meta.get("ETag", "").strip('"'), Recording.Status.UPLOADED
        rec.save(update_fields=["size_bytes", "etag", "status"])
        Activity.objects.create(
            lead=rec.lead, user=request.user, kind=Activity.Kind.CALL,
            body=f"Call recording uploaded ({rec.duration_seconds // 60}m {rec.duration_seconds % 60}s)",
        )
        touch_contact(rec.lead, request.user)
        audit.log(request, "recording.uploaded", rec, lead=rec.lead_id, size=size)
        return Response(RecordingSerializer(rec, context={"request": request}).data)

    @action(detail=True, methods=["get"], throttle_classes=[RecordingUrlThrottle])
    def url(self, request, pk=None):
        rec = self.get_object()  # queryset scoping enforces who may listen
        audit.log(request, "recording.accessed", rec, lead=rec.lead_id)
        return Response({"url": storage.presign_download(rec.s3_key, rec.content_type),
                         "expires_in": settings.PRESIGN_DOWNLOAD_SECONDS})
