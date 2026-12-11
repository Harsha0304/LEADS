import logging
import re

from botocore.exceptions import BotoCoreError, ClientError
from django.db.models import F, Prefetch
from django.utils import timezone
from rest_framework import serializers, status, viewsets
from rest_framework.decorators import action, api_view
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import SAFE_METHODS, BasePermission
from rest_framework.response import Response

from automation import notify as nt
from core import audit
from leads.models import Activity, Lead
from recordings import storage

from .models import DocumentShare, Project, ProjectDocument

log = logging.getLogger(__name__)

MAX_BYTES = 25 * 1024 * 1024
TYPES = {"application/pdf": "pdf", "image/jpeg": "jpg", "image/png": "png", "image/webp": "webp"}
# Link previews (WhatsApp fetches the link to draw a card when the agent pastes it) must not count as the customer opening it.
BOTS = re.compile(r"whatsapp|facebookexternalhit|facebot|meta-externalagent|telegrambot|twitterbot|slackbot|discordbot|linkedinbot|"
                  r"skypeuripreview|googlebot|bingbot|preview|crawler|spider|\bbot\b", re.I)


class StorageError(serializers.ValidationError):
    pass


class DocumentSerializer(serializers.ModelSerializer):
    shares = serializers.IntegerField(source="share_count", read_only=True, default=0)

    class Meta:
        model = ProjectDocument
        fields = ["id", "project", "title", "kind", "filename", "content_type", "size_bytes", "status", "is_active", "shares", "created_at"]
        read_only_fields = ["id", "project", "filename", "content_type", "size_bytes", "status", "shares", "created_at"]


class ProjectSerializer(serializers.ModelSerializer):
    documents = serializers.SerializerMethodField()
    leads = serializers.IntegerField(source="lead_count", read_only=True, default=0)

    class Meta:
        model = Project
        fields = ["id", "name", "location", "map_url", "price_range", "status", "description", "is_active", "documents", "leads", "created_at"]
        read_only_fields = ["id", "documents", "leads", "created_at"]

    def get_documents(self, o):
        docs = getattr(o, "visible_docs", None)
        if docs is None:
            docs = o.documents.filter(status="ready", is_active=True)
        return DocumentSerializer(docs, many=True).data


class ManageOrRead(BasePermission):
    def has_permission(self, request, view):
        u = request.user
        return bool(u and u.is_authenticated and (request.method in SAFE_METHODS or u.can("projects.manage")))


class ProjectViewSet(viewsets.ModelViewSet):
    """Everyone sees active projects and their ready documents; managers add/edit projects and upload files.
    No delete: switch a project or a document off instead, which also stops its links working."""
    serializer_class = ProjectSerializer
    permission_classes = [ManageOrRead]
    pagination_class = None
    http_method_names = ["get", "post", "patch", "head", "options"]

    def get_queryset(self):
        from django.db.models import Count

        manage = self.request.user.can("projects.manage")
        docs = ProjectDocument.objects.annotate(share_count=Count("shares"))
        docs = docs.exclude(status="pending") if manage else docs.filter(status="ready", is_active=True)
        qs = Project.objects.annotate(lead_count=Count("leads", distinct=True)).prefetch_related(
            Prefetch("documents", queryset=docs, to_attr="visible_docs"))
        return qs if manage else qs.filter(is_active=True)

    def perform_create(self, serializer):
        audit.log(self.request, "project.created", serializer.save())

    def perform_update(self, serializer):
        audit.log(self.request, "project.changed", serializer.save(), fields=list(self.request.data.keys()))

    @action(detail=True, methods=["post"])
    def documents(self, request, pk=None):
        """Step 1 of an upload: register the file and get a short-lived S3 upload form. The browser sends the file
        straight to S3 (it never passes through this server), then calls /documents/<id>/complete/."""
        project = self.get_object()
        d = request.data
        ctype = str(d.get("content_type", "")).lower()
        if ctype not in TYPES:
            raise serializers.ValidationError({"file": "Upload a PDF or a JPG / PNG / WEBP image"})
        try:
            size = int(d.get("size") or 0)
        except (TypeError, ValueError):
            size = 0
        if size <= 0 or size > MAX_BYTES:
            raise serializers.ValidationError({"file": "Files must be under 25 MB"})
        kind = d.get("kind") if d.get("kind") in ProjectDocument.Kind.values else ProjectDocument.Kind.BROCHURE
        filename = str(d.get("filename") or f"document.{TYPES[ctype]}")[:160]
        title = (str(d.get("title") or "").strip() or filename.rsplit(".", 1)[0])[:120]
        if not storage.configured():
            raise serializers.ValidationError({"file": storage.NOT_CONNECTED.split(". ")[0] + ". An admin must connect Amazon S3 under Integrations."})
        doc = ProjectDocument(project=project, title=title, kind=kind, filename=filename, content_type=ctype,
                              size_bytes=size, uploaded_by=request.user)
        doc.s3_key = f"documents/project-{project.pk}/{doc.id}.{TYPES[ctype]}"
        try:
            post = storage.presign_upload(doc.s3_key, ctype, MAX_BYTES)
        except (BotoCoreError, ClientError) as e:
            raise serializers.ValidationError({"file": storage.explain(e)})
        doc.save()
        return Response({"document": DocumentSerializer(doc).data, "upload": post}, status=status.HTTP_201_CREATED)


class DocumentViewSet(viewsets.GenericViewSet):
    serializer_class = DocumentSerializer
    queryset = ProjectDocument.objects.select_related("project")

    def _need(self, perm):
        if not self.request.user.can(perm):
            raise PermissionDenied("Your role cannot do this")

    def partial_update(self, request, pk=None):
        self._need("projects.manage")
        doc = self.get_object()
        ser = self.get_serializer(doc, data={k: request.data[k] for k in ("title", "kind", "is_active") if k in request.data}, partial=True)
        ser.is_valid(raise_exception=True)
        ser.save()
        audit.log(request, "document.changed", doc, fields=list(request.data.keys()))
        return Response(ser.data)

    @action(detail=True, methods=["post"])
    def complete(self, request, pk=None):
        self._need("projects.manage")
        doc = self.get_object()
        if doc.status == "ready":
            return Response(self.get_serializer(doc).data)
        try:
            meta = storage.head(doc.s3_key)
        except (BotoCoreError, ClientError) as e:
            raise serializers.ValidationError({"file": f"The file did not reach storage. {storage.explain(e)}"})
        doc.size_bytes, doc.status = meta.get("ContentLength", doc.size_bytes), "ready"
        doc.save(update_fields=["size_bytes", "status"])
        audit.log(request, "document.uploaded", doc, project=doc.project_id)
        return Response(self.get_serializer(doc).data)

    @action(detail=True, methods=["get"])
    def url(self, request, pk=None):
        """Staff preview of the file (not counted as a customer open)."""
        doc = self.get_object()
        if not (request.user.can("projects.manage") or (doc.is_active and doc.status == "ready")):
            raise PermissionDenied("This document is switched off")
        try:
            return Response({"url": storage.presign_download(doc.s3_key, doc.content_type, doc.filename)})
        except (BotoCoreError, ClientError) as e:
            raise serializers.ValidationError(storage.explain(e))


def _lead_for(request, pk):
    lead = Lead.objects.filter(pk=pk).select_related("assigned_to").first()
    u = request.user
    if not lead or not (u.can("leads.view_all") or lead.assigned_to_id == u.id):
        return None
    return lead


@api_view(["GET", "POST"])
def lead_shares(request, pk):
    """GET: what was sent to this customer and whether they opened it. POST {document}: make a new link to send."""
    lead = _lead_for(request, pk)
    if lead is None:
        return Response(status=404)
    if request.method == "POST":
        if not request.user.can("documents.share"):
            raise PermissionDenied("Your role cannot share documents")
        doc = ProjectDocument.objects.filter(pk=request.data.get("document"), status="ready", is_active=True,
                                             project__is_active=True).select_related("project").first() \
            if request.data.get("document") else None
        if not doc:
            raise serializers.ValidationError({"document": "Choose a document"})
        sh = DocumentShare.objects.create(document=doc, lead=lead, shared_by=request.user)
        Activity.objects.create(lead=lead, user=request.user, kind=Activity.Kind.SYSTEM,
                                body=f"Shared {doc.project.name}: {doc.title} ({doc.get_kind_display().lower()})")
        if lead.project_id is None:
            Lead.objects.filter(pk=lead.pk).update(project=doc.project)
        audit.log(request, "document.shared", doc, lead=lead.pk)
        return Response(_share_row(sh), status=status.HTTP_201_CREATED)
    rows = DocumentShare.objects.filter(lead=lead).select_related("document__project", "shared_by")
    return Response([_share_row(s) for s in rows])


def _share_row(s):
    return {"id": s.id, "token": s.token, "path": f"/api/public/d/{s.token}", "title": s.document.title, "kind": s.document.kind,
            "project": s.document.project.name, "shared_by": s.shared_by.name if s.shared_by else None, "is_active": s.is_active,
            "opened_count": s.opened_count, "first_opened_at": s.first_opened_at, "last_opened_at": s.last_opened_at,
            "created_at": s.created_at}


def open_share(request, token):
    """Count a customer opening a shared link and return a fresh 10-minute S3 link, or None if it is switched off."""
    s = DocumentShare.objects.filter(token=token, is_active=True, document__is_active=True, document__status="ready") \
        .select_related("document", "document__project", "lead", "lead__assigned_to", "shared_by").first()
    if not s:
        return None
    try:
        url = storage.presign_download(s.document.s3_key, s.document.content_type, s.document.filename, expires=600)
    except (BotoCoreError, ClientError) as e:
        log.warning("share %s: storage problem %s", s.pk, e.__class__.__name__)
        return None
    if request.method == "GET" and not BOTS.search(request.META.get("HTTP_USER_AGENT", "")):
        now = timezone.now()
        first = DocumentShare.objects.filter(pk=s.pk, first_opened_at__isnull=True).update(first_opened_at=now)
        DocumentShare.objects.filter(pk=s.pk).update(opened_count=F("opened_count") + 1, last_opened_at=now)
        if first:
            what = f"{s.document.project.name}: {s.document.title}"
            Activity.objects.create(lead=s.lead, kind=Activity.Kind.SYSTEM, body=f"Customer opened the {s.document.get_kind_display().lower()} ({what})")
            who = s.lead.assigned_to or s.shared_by
            if who:
                nt.notify([who], "message", f"{s.lead.name or 'Your lead'} opened the {s.document.get_kind_display().lower()}",
                          f"{what}. A good moment to call.", s.lead)
    return url


@api_view(["PATCH"])
def share_update(request, pk):
    """Switch one sent link off (e.g. an old price list)."""
    s = DocumentShare.objects.filter(pk=pk).select_related("lead").first()
    if not s or not (request.user.can("leads.view_all") or s.lead.assigned_to_id == request.user.id or s.shared_by_id == request.user.id):
        return Response(status=404)
    s.is_active = bool(request.data.get("is_active"))
    s.save(update_fields=["is_active"])
    audit.log(request, "document.share_changed", s, active=s.is_active)
    return Response(_share_row(s))
