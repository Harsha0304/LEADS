from django.contrib.auth import authenticate, password_validation
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers, viewsets
from rest_framework.exceptions import AuthenticationFailed, PermissionDenied
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle
from rest_framework.views import APIView
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenRefreshView

from core import audit

from .models import User
from .permissions import Perm


class LoginThrottle(AnonRateThrottle):
    scope = "login"


class UserSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, required=False)
    permissions = serializers.ListField(read_only=True)

    class Meta:
        model = User
        fields = ["id", "email", "name", "phone", "role", "is_active", "track_location", "permissions", "password"]

    def validate_password(self, value):
        try:
            password_validation.validate_password(value)
        except DjangoValidationError as e:
            raise serializers.ValidationError(list(e.messages))
        return value

    def create(self, data):
        pwd = data.pop("password", None)
        if not pwd:
            raise serializers.ValidationError({"password": "Required"})
        return User.objects.create_user(password=pwd, **data)

    def update(self, inst, data):
        pwd = data.pop("password", None)
        for k, v in data.items():
            setattr(inst, k, v)
        if pwd:
            inst.set_password(pwd)
        inst.save()
        return inst


class LoginView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [LoginThrottle]

    def post(self, request):
        email = str(request.data.get("email", "")).strip().lower()
        password = request.data.get("password", "")
        user = authenticate(request=request, username=email, password=password)
        if not user or not user.is_active:
            audit.log(request, "auth.login_failed", email=email)
            raise AuthenticationFailed("Invalid credentials")
        client = "app" if request.headers.get("X-Client", "").lower() == "app" else "web"
        if not user.can(f"access.{client}"):
            audit.log(request, "auth.login_blocked", user, user=user, client=client)
            raise PermissionDenied(f"Your role is not allowed to sign in on the {'Android app' if client == 'app' else 'desktop website'}.")
        refresh = RefreshToken.for_user(user)
        audit.log(request, "auth.login", user, user=user)
        from attendance.services import start_session
        start_session(user, request)
        return Response({
            "access": str(refresh.access_token),
            "refresh": str(refresh),
            "user": UserSerializer(user).data,
        })


class RefreshThrottle(AnonRateThrottle):
    scope = "refresh"


class RefreshView(TokenRefreshView):
    throttle_classes = [RefreshThrottle]


class MeView(APIView):
    def get(self, request):
        return Response(UserSerializer(request.user).data)


class ChangePasswordView(APIView):
    def post(self, request):
        old, new = request.data.get("old_password", ""), request.data.get("new_password", "")
        if not request.user.check_password(old):
            raise serializers.ValidationError({"old_password": "Incorrect"})
        try:
            password_validation.validate_password(new, request.user)
        except DjangoValidationError as e:
            raise serializers.ValidationError({"new_password": list(e.messages)})
        request.user.set_password(new)
        request.user.save()
        audit.log(request, "auth.password_changed", request.user)
        return Response({"ok": True})


class AgentListView(APIView):
    """Minimal active-agent list so managers can reassign leads without full user-admin rights."""

    permission_classes = [Perm("leads.assign")]

    def get(self, request):
        qs = User.objects.filter(role=User.Role.AGENT, is_active=True).order_by("name")
        return Response([{"id": u.id, "name": u.name} for u in qs])


class UserViewSet(viewsets.ModelViewSet):
    """Admin-only user management. Users are deactivated, never deleted (preserves history)."""

    permission_classes = [Perm("users.manage")]
    serializer_class = UserSerializer
    queryset = User.objects.all().order_by("name")
    http_method_names = ["get", "post", "patch", "head", "options"]
    pagination_class = None

    def perform_create(self, serializer):
        u = serializer.save()
        audit.log(self.request, "user.created", u, role=u.role)

    def perform_update(self, serializer):
        if "track_location" in self.request.data and not self.request.user.can("location.manage"):
            raise PermissionDenied("You cannot change location tracking")
        u = serializer.save()
        audit.log(self.request, "user.updated", u, fields=list(self.request.data.keys()))


class RolesView(APIView):
    """Roles & access matrix. Read: any signed-in admin/role manager. Write: roles.manage (admin only)."""
    permission_classes = [Perm("roles.manage")]

    def get(self, request):
        from . import rbac
        return Response({
            "permissions": [{"key": k, "group": g, "label": l, "where": w, "admin_only": k in rbac.ADMIN_ONLY} for k, (g, l, w) in rbac.PERMISSIONS.items()],
            "roles": {r: sorted(rbac.role_perms(r)) for r in rbac.ROLES},
        })

    def post(self, request):
        from . import rbac
        from .models import RolePermission
        role, perm, allowed = request.data.get("role"), request.data.get("perm"), request.data.get("allowed")
        if role not in ("manager", "agent") or perm not in rbac.PERMISSIONS or not isinstance(allowed, bool):
            raise serializers.ValidationError("Invalid change (the admin role is always full access)")
        if perm in rbac.ADMIN_ONLY:
            raise serializers.ValidationError("This permission is reserved for admins")
        RolePermission.objects.update_or_create(role=role, perm=perm, defaults={"allowed": allowed})
        rbac.invalidate()
        audit.log(request, "roles.changed", None, role=role, perm=perm, allowed=allowed)
        return Response({"ok": True, "roles": {r: sorted(rbac.role_perms(r)) for r in rbac.ROLES}})
