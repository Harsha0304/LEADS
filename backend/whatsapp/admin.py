from django.contrib import admin

from .models import WhatsAppMessage, WhatsAppTemplate

admin.site.register(WhatsAppTemplate)


@admin.register(WhatsAppMessage)
class MessageAdmin(admin.ModelAdmin):
    list_display = ("created_at", "lead", "direction", "sent_by", "state", "automated")
    readonly_fields = [f.name for f in WhatsAppMessage._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
