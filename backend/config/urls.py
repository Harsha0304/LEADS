from django.contrib import admin
from core import integrations as core_integrations
from django.urls import include, path
from rest_framework.routers import DefaultRouter

from core.views import AuditViewSet

audit_router = DefaultRouter()
audit_router.register("audit", AuditViewSet, basename="audit")

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/auth/", include("accounts.urls")),
    path("api/", include("leads.urls")),
    path("api/", include("recordings.urls")),
    path("api/", include(audit_router.urls)),
    path("api/", include("whatsapp.urls")),
    path("api/", include("automation.urls")),
    path("api/", include("reports.urls")),
    path("api/", include("attendance.urls")),
    path("api/admin/integrations/", core_integrations.integrations),
    path("api/admin/integrations/test/", core_integrations.test_connection),
    path("webhooks/", include("leads.webhook_urls")),
]
