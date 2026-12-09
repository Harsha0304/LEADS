from django.urls import path

from . import views

urlpatterns = [
    path("attendance/heartbeat/", views.heartbeat),
    path("attendance/clock-out/", views.clock_out),
    path("attendance/me/", views.me),
    path("attendance/location/", views.location),
    path("attendance/live/", views.live),
    path("attendance/report/", views.report),
    path("attendance/trail/<int:pk>/", views.trail),
]
