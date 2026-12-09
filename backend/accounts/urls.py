from django.urls import path
from rest_framework.routers import DefaultRouter

from . import views

router = DefaultRouter()
router.register("users", views.UserViewSet, basename="user")

urlpatterns = [
    path("login/", views.LoginView.as_view()),
    path("refresh/", views.RefreshView.as_view()),
    path("me/", views.MeView.as_view()),
    path("agents/", views.AgentListView.as_view()),
    path("roles/", views.RolesView.as_view()),
    path("change-password/", views.ChangePasswordView.as_view()),
] + router.urls
