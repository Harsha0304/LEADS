from django.urls import path

from . import webhooks

from recordings import telephony_views

from whatsapp import views as wa_views

urlpatterns = [
    path("whatsapp/", wa_views.whatsapp_webhook),
    path("telephony/", telephony_views.telephony_webhook),
    path("meta/", webhooks.meta_webhook),
    path("google/", webhooks.google_webhook),
    path("website/", webhooks.website_webhook),
]
