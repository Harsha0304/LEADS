from rest_framework import serializers, viewsets

from accounts.permissions import Perm

from .models import AuditLog


class AuditSerializer(serializers.ModelSerializer):
    user_name = serializers.CharField(source="user.name", default="—", read_only=True)

    class Meta:
        model = AuditLog
        fields = ["id", "user_name", "action", "object_type", "object_id", "ip", "meta", "created_at"]


class AuditViewSet(viewsets.ReadOnlyModelViewSet):
    permission_classes = [Perm("audit.view")]
    serializer_class = AuditSerializer
    queryset = AuditLog.objects.select_related("user")
    filterset_fields = ["action", "user"]
    search_fields = ["action", "user__name", "object_id"]
