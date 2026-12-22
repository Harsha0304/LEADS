from django.contrib import admin
from core import integrations as core_integrations
from django.conf import settings
from django.http import FileResponse, Http404
from django.urls import include, path, re_path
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
    path("api/", include("projects.urls")),
    path("api/public/", include("leads.public_urls")),
    path("api/admin/integrations/", core_integrations.integrations),
    path("api/admin/integrations/test/", core_integrations.test_connection),
    path("api/admin/integrations/meta/sync/", core_integrations.meta_sync_view),
    path("api/admin/integrations/meta/subscribe/", core_integrations.meta_subscribe_view),
    path("webhooks/", include("leads.webhook_urls")),
    path("api/webhooks/", include("leads.webhook_urls")),  # same endpoints; this path is proxied by BDMS nginx
]


def spa(request, *a, **k):
    """Any non-API page (e.g. /leads/5) returns the React app; the browser router takes over."""
    index = settings.BASE_DIR / "frontend_dist" / "index.html"
    if not index.exists():
        raise Http404
    return FileResponse(open(index, "rb"), content_type="text/html")


urlpatterns += [re_path(r"^(?!api/|admin/|webhooks/|static/).*$", spa)]
