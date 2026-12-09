from rest_framework.permissions import BasePermission


def Perm(*perms):
    """DRF permission class: user must hold ALL of the named permissions."""
    class _P(BasePermission):
        def has_permission(self, request, view):
            u = request.user
            return bool(u and u.is_authenticated and all(u.can(p) for p in perms))
    _P.__name__ = "Perm_" + "_".join(p.replace(".", "_") for p in perms)
    return _P


class IsManagerOrAdmin(BasePermission):  # legacy: anyone who can see the whole team
    def has_permission(self, request, view):
        u = request.user
        return bool(u and u.is_authenticated and u.can("leads.view_all"))


class IsAdmin(BasePermission):
    def has_permission(self, request, view):
        u = request.user
        return bool(u and u.is_authenticated and u.role == "admin")
