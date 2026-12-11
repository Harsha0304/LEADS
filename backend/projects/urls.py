from django.urls import path
from rest_framework.routers import DefaultRouter

from . import views

router = DefaultRouter()
router.register("projects", views.ProjectViewSet, basename="project")
router.register("documents", views.DocumentViewSet, basename="document")

urlpatterns = [
    path("leads/<int:pk>/shares/", views.lead_shares),
    path("shares/<int:pk>/", views.share_update),
] + router.urls
