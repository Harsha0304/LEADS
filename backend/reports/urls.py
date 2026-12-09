from django.urls import path

from . import views

urlpatterns = [
    path("reports/team/", views.team),
    path("reports/team.csv", views.export_team),
    path("reports/agent/<int:pk>/", views.agent_detail),
    path("reports/leaderboard/", views.leaderboard),
    path("reports/handling/", views.handling),
    path("reports/handling.csv", views.export_handling),
    path("reports/sources/", views.sources),
]
