from django.urls import path
from rest_framework.routers import DefaultRouter

from . import views

router = DefaultRouter()
router.register("leads", views.LeadViewSet, basename="lead")
router.register("followups", views.FollowUpViewSet, basename="followup")

urlpatterns = [path("dashboard/", views.dashboard)] + router.urls
