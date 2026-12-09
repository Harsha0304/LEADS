from django.urls import path
from rest_framework.routers import DefaultRouter

from . import views

router = DefaultRouter()
router.register("automation/rules", views.RuleViewSet, basename="campaign-rule")

urlpatterns = [
    path("notifications/", views.notifications),
    path("notifications/read/", views.notifications_read),
    path("automation/settings/", views.settings_view),
    path("automation/incentive/", views.incentive_view),
] + router.urls
