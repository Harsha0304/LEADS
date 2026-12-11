from django.contrib import admin

from .models import DocumentShare, Project, ProjectDocument


@admin.register(Project)
class ProjectAdmin(admin.ModelAdmin):
    list_display = ("name", "location", "status", "is_active")


@admin.register(ProjectDocument)
class ProjectDocumentAdmin(admin.ModelAdmin):
    list_display = ("title", "project", "kind", "status", "is_active", "created_at")
    readonly_fields = ("s3_key",)


@admin.register(DocumentShare)
class DocumentShareAdmin(admin.ModelAdmin):
    list_display = ("document", "lead", "shared_by", "opened_count", "first_opened_at", "is_active")
    readonly_fields = ("token",)
