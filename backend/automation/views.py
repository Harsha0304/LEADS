from django.conf import settings
from rest_framework import serializers, viewsets
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import SAFE_METHODS, BasePermission
from rest_framework.response import Response

from accounts.permissions import Perm
from core import audit
from leads.models import LeadSource
from whatsapp import client as wa_client

from .models import AutomationSettings, CampaignRule, IncentivePlan, Notification


# ───────── notifications (every user: their own feed) ─────────
@api_view(["GET"])
def notifications(request):
    from .engine import maybe_run_cycle
    maybe_run_cycle()  # keeps reminders/timeouts running even without the separate worker (at most once a minute)
    qs = Notification.objects.filter(user=request.user)
    after = request.query_params.get("after")
    unread = qs.filter(is_read=False).count()
    if after and after.isdigit():
        qs = qs.filter(id__gt=int(after))
    rows = qs.select_related("lead")[:30]
    return Response({"unread": unread, "results": [
        {"id": n.id, "kind": n.kind, "title": n.title, "body": n.body, "lead": n.lead_id, "is_read": n.is_read,
         "claimable": n.kind == "new_lead" and n.lead is not None and n.lead.assigned_to_id is None, "created_at": n.created_at}
        for n in rows]})


@api_view(["POST"])
def notifications_read(request):
    qs = Notification.objects.filter(user=request.user, is_read=False)
    ids = request.data.get("ids")
    if ids:
        qs = qs.filter(id__in=[i for i in ids if isinstance(i, int)])
    qs.update(is_read=True)
    return Response({"ok": True})


# ───────── settings (managers read, admin writes) ─────────
class SettingsSerializer(serializers.ModelSerializer):
    class Meta:
        model = AutomationSettings
        exclude = ["id"]
        read_only_fields = ["last_cycle_at"]


class IncentiveSerializer(serializers.ModelSerializer):
    class Meta:
        model = IncentivePlan
        exclude = ["id"]


class RuleSerializer(serializers.ModelSerializer):
    template_label = serializers.CharField(source="template.label", read_only=True)

    class Meta:
        model = CampaignRule
        fields = ["id", "keyword", "template", "template_label", "is_active"]


def _singleton_view(model, serializer_cls, audit_action):
    @api_view(["GET", "PATCH"])
    def view(request):
        u = request.user
        if not u.can("settings.view"):
            return Response(status=403)
        obj = model.get()
        if request.method == "PATCH":
            if not u.can("settings.manage"):
                return Response(status=403)
            ser = serializer_cls(obj, data=request.data, partial=True)
            ser.is_valid(raise_exception=True)
            ser.save()
            audit.log(request, audit_action, obj, fields=list(request.data.keys()))
        return Response(serializer_cls(obj).data)
    return view


settings_view = _singleton_view(AutomationSettings, SettingsSerializer, "settings.automation_changed")
incentive_view = _singleton_view(IncentivePlan, IncentiveSerializer, "settings.incentive_changed")


class RuleAccess(BasePermission):
    def has_permission(self, request, view):
        u = request.user
        return bool(u and u.is_authenticated and u.can("settings.view" if request.method in SAFE_METHODS else "settings.manage"))


class RuleViewSet(viewsets.ModelViewSet):
    serializer_class = RuleSerializer
    permission_classes = [RuleAccess]
    queryset = CampaignRule.objects.select_related("template")
    pagination_class = None
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]
