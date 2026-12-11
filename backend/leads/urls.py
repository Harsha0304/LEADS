from django.urls import path
from rest_framework.routers import DefaultRouter

from . import views

router = DefaultRouter()
router.register("leads", views.LeadViewSet, basename="lead")
router.register("followups", views.FollowUpViewSet, basename="followup")
router.register("sources", views.LeadSourceViewSet, basename="source")

urlpatterns = [path("dashboard/", views.dashboard)] + router.urls
