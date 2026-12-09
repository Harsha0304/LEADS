from django.contrib import admin

from .models import CallLog, Recording

admin.site.register(CallLog)


@admin.register(Recording)
class RecordingAdmin(admin.ModelAdmin):
    list_display = ("id", "lead", "agent", "started_at", "duration_seconds", "status")
    readonly_fields = [f.name for f in Recording._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
