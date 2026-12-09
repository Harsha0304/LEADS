from django.urls import path
from rest_framework.routers import DefaultRouter

from . import views

router = DefaultRouter()
router.register("whatsapp/templates", views.TemplateViewSet, basename="wa-template")

urlpatterns = [
    path("whatsapp/conversations/", views.conversations),
    path("whatsapp/leads/<int:pk>/messages/", views.lead_messages),
] + router.urls
