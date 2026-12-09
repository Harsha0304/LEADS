from .models import AuditLog


def client_ip(request):
    # Behind a trusted proxy/load balancer the last hop appends the real client address.
    fwd = request.META.get("HTTP_X_FORWARDED_FOR")
    if fwd:
        return fwd.split(",")[-1].strip()
    return request.META.get("REMOTE_ADDR")


def log(request, action, obj=None, user=None, **meta):
    u = user or getattr(request, "user", None)
    AuditLog.objects.create(
        user=u if getattr(u, "is_authenticated", False) else None,
        action=action,
        object_type=obj.__class__.__name__ if obj is not None else "",
        object_id=str(obj.pk) if obj is not None else "",
        ip=client_ip(request),
        user_agent=request.META.get("HTTP_USER_AGENT", "")[:256],
        meta=meta,
    )
