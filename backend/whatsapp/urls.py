from django.urls import path
from rest_framework.routers import DefaultRouter

from . import views

router = DefaultRouter()
router.register("whatsapp/templates", views.TemplateViewSet, basename="wa-template")
router.register("whatsapp/quick-messages", views.QuickMessageViewSet, basename="wa-quick")

urlpatterns = [
    path("whatsapp/conversations/", views.conversations),
    path("whatsapp/leads/<int:pk>/messages/", views.lead_messages),
    path("whatsapp/leads/<int:pk>/personal/", views.personal_message),
] + router.urls
