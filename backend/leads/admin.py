from django.contrib import admin

from .models import Activity, FollowUp, Lead, LeadSource


@admin.register(LeadSource)
class LeadSourceAdmin(admin.ModelAdmin):
    list_display = ("name", "kind", "is_active")
    readonly_fields = ("token",)


@admin.register(Lead)
class LeadAdmin(admin.ModelAdmin):
    list_display = ("name", "phone", "status", "assigned_to", "source", "created_at")
    list_filter = ("status", "source")
    search_fields = ("name", "phone", "email")


admin.site.register(Activity)
admin.site.register(FollowUp)
