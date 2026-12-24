from django.urls import path
from rest_framework.routers import DefaultRouter

from . import telephony_views
from .views import RecordingViewSet

router = DefaultRouter()
router.register("recordings", RecordingViewSet, basename="recording")
urlpatterns = [
    path("leads/<int:pk>/call/", telephony_views.call_lead),
    path("leads/<int:pk>/dial/", telephony_views.dial_number),
] + router.urls
