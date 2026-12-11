from django.urls import path

from . import public

urlpatterns = [
    path("forms/<str:token>/", public.form),
    path("d/<str:token>/", public.shared_document),
    path("d/<str:token>", public.shared_document),  # links pasted into WhatsApp sometimes lose the trailing slash
]
