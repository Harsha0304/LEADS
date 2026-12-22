import logging
import uuid

from botocore.exceptions import BotoCoreError, ClientError
from django.conf import settings
from django.core.exceptions import ValidationError as DjangoValidationError
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from rest_framework.exceptions import APIException, PermissionDenied
from rest_framework import mixins, serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.throttling import UserRateThrottle

from core import audit
from leads.models import Activity, Lead
from leads.privacy import policy
from leads.services import touch_contact

from . import storage
from .models import Recording

log = logging.getLogger(__name__)

EXT = {"audio/mp4": "m4a", "audio/m4a": "m4a", "audio/x-m4a": "m4a", "audio/aac": "aac", "audio/mpeg": "mp3",
       "audio/wav": "wav", "audio/x-wav": "wav", "audio/ogg": "ogg", "audio/webm": "webm", "audio/3gpp": "3gp"}


class StorageNotReady(APIException):
    """Amazon S3 is not connected yet. The phone keeps the recording and retries by itself."""
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    default_detail = storage.NOT_CONNECTED
    default_code = "storage_not_ready"


class StorageProblem(APIException):
    """S3 is connected but refused or could not be reached; the detail says what to fix."""
    status_code = status.HTTP_502_BAD_GATEWAY
    default_detail = "Storage is not working right now."
    default_code = "storage_problem"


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


class RecordingViewSet(mixins.DestroyModelMixin, viewsets.ReadOnlyModelViewSet):
    """No update endpoint on purpose: recordings are evidence. Only an admin can delete one (records.delete).
    Retention/expiry is otherwise handled by S3 lifecycle + Object Lock, not by the app."""

    serializer_class = RecordingSerializer
    filterset_fields = ["lead", "agent"]
    ordering_fields = ["started_at"]

    def get_queryset(self):
        qs = Recording.objects.filter(status=Recording.Status.UPLOADED).select_related("agent", "lead")
        u = self.request.user
        return qs if u.can("recordings.view_all") else qs.filter(lead__assigned_to=u)

    def destroy(self, request, *args, **kwargs):
        if not request.user.can("records.delete"):
            raise PermissionDenied("Only an admin can delete recordings")
        rec = self.get_object()
        from leads.erase import delete_recordings
        info = {"lead": rec.lead_id, "agent": rec.agent.name, "started_at": rec.started_at.isoformat(), "s3_key": rec.s3_key}
        removed = delete_recordings(Recording.objects.filter(pk=rec.pk))
        audit.log(request, "recording.deleted", rec, **info, file_kept=bool(removed["files_kept"]))
        return Response({"deleted": True, "file_deleted": not removed["files_kept"]})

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
        # A phone that retries sends the same id every time, so one call never becomes several rows or files.
        rec = None
        if d.get("id"):
            try:
                rid = uuid.UUID(str(d["id"]))
            except ValueError:
                raise serializers.ValidationError({"id": "Invalid id"})
            rec = Recording.objects.filter(pk=rid).first()
            if rec and (rec.agent_id != request.user.id or rec.lead_id != lead.pk):
                raise serializers.ValidationError({"id": "Invalid id"})  # someone else's recording: say nothing more
        else:
            rid = uuid.uuid4()
        if rec and rec.status == Recording.Status.UPLOADED:
            return Response({"id": str(rec.id), "uploaded": True})  # an earlier try already finished
        if not storage.configured():
            raise StorageNotReady()
        started = parse_datetime(str(d.get("started_at", ""))) or timezone.now()
        try:
            duration = max(0, int(d.get("duration_seconds") or 0))
        except (TypeError, ValueError):
            duration = 0
        key = rec.s3_key if rec else f"recordings/{started:%Y/%m}/lead-{lead.pk}/{rid}.{EXT[ctype]}"
        try:
            post = storage.presign_upload(key, rec.content_type if rec else ctype)
        except (BotoCoreError, ClientError) as e:  # nothing is saved yet, so a failed try leaves no stray row behind
            log.warning("could not prepare a recording upload: %s", e.__class__.__name__)
            raise StorageProblem(storage.explain(e))
        created = rec is None
        if created:
            rec, created = Recording.objects.get_or_create(pk=rid, defaults=dict(
                lead=lead, agent=request.user, s3_key=key, content_type=ctype,
                started_at=started, duration_seconds=duration,
                direction="incoming" if d.get("direction") == "incoming" else "outgoing",
                consent_announced=bool(d.get("consent_announced")),
                source="manual" if d.get("source") == "manual" else "app",
            ))
        return Response({"id": str(rec.id), "upload": post}, status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)

    @action(detail=False, methods=["get"])
    def health(self, request):
        """Lets the Call library explain an empty list: nothing can be saved until storage is connected."""
        return Response({"storage_ready": storage.configured()})

    @action(detail=True, methods=["post"], url_path="complete")
    def complete(self, request, pk=None):
        # Only the uploader may finalise their own pending recording.
        try:
            rec = Recording.objects.get(pk=pk, agent=request.user)
        except (Recording.DoesNotExist, DjangoValidationError):
            return Response(status=status.HTTP_404_NOT_FOUND)
        if rec.status == Recording.Status.UPLOADED:
            return Response(RecordingSerializer(rec, context={"request": request}).data)
        if not storage.configured():
            raise StorageNotReady()
        try:
            meta = storage.head(rec.s3_key)
        except ClientError as e:
            if str(e.response.get("Error", {}).get("Code", "")) in ("404", "NoSuchKey", "NotFound"):
                return Response({"detail": "The file has not reached storage yet. Upload it again."}, status=status.HTTP_409_CONFLICT)
            log.warning("recording %s: storage check failed: %s", rec.pk, e.response.get("Error", {}).get("Code"))
            raise StorageProblem(storage.explain(e))
        except BotoCoreError as e:
            raise StorageProblem(storage.explain(e))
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
