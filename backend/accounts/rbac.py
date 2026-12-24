"""Role-based access. Every capability is a named permission; each role's set is editable by an admin
(Roles & access page). Admin always has everything, so nobody can lock themselves out."""
import time

# key: (group, label, where)   where: "web" | "app" | "both"  (UI surface the feature lives on)
PERMISSIONS = {
    "access.web":          ("Sign-in", "Sign in on the desktop website", "web"),
    "access.app":          ("Sign-in", "Sign in on the Android app", "app"),
    "leads.claim":         ("Leads", "Claim new leads from the pool", "both"),
    "leads.view_all":      ("Leads", "See every lead (not only own)", "both"),
    "leads.assign":        ("Leads", "Assign / reassign leads", "web"),
    "leads.view_phone":    ("Leads", "See full customer phone numbers", "both"),
    "leads.import":        ("Leads", "Import leads from a CSV (Facebook / Google / sheets)", "web"),
    "leads.export":        ("Leads", "Export leads to CSV", "web"),
    "pipeline.board":      ("Leads", "Pipeline board (drag & drop)", "web"),
    "calls.office_line":   ("Calling", "Call through the office line (recorded)", "app"),
    "calls.sim_record":    ("Calling", "Record SIM calls from the app", "app"),
    "recordings.view_all": ("Calling", "Listen to every team recording", "web"),
    "whatsapp.send":       ("WhatsApp", "Send WhatsApp from the company number", "both"),
    "whatsapp.view_all":   ("WhatsApp", "See all WhatsApp conversations", "web"),
    "whatsapp.personal":   ("WhatsApp", "Message customers from own WhatsApp (shows their number)", "both"),
    "documents.share":     ("Projects", "Share brochures and project details with customers", "both"),
    "projects.manage":     ("Projects", "Add projects and upload brochures / price lists", "web"),
    "leaderboard.view":    ("Performance", "View the leaderboard", "both"),
    "reports.view":        ("Performance", "Team reports and handling log", "web"),
    "reports.export":      ("Performance", "Export reports to CSV", "web"),
    "attendance.view":     ("People", "See team attendance and hours", "web"),
    "location.view":       ("People", "View location trails", "web"),
    "location.manage":     ("People", "Switch location tracking on or off", "web"),
    "users.manage":        ("Administration", "Create and manage users", "web"),
    "settings.view":       ("Administration", "View automation settings", "web"),
    "settings.manage":     ("Administration", "Change automations, templates, incentives", "web"),
    "integrations.manage": ("Administration", "Connect WhatsApp, S3, Meta, Google", "web"),
    "audit.view":          ("Administration", "View the audit log", "web"),
    "records.delete":      ("Administration", "Delete leads and call recordings (permanent)", "web"),
    "roles.manage":        ("Administration", "Edit roles and access", "web"),
}

ROLES = ["admin", "manager", "agent"]
ADMIN_ONLY = {"roles.manage", "integrations.manage", "records.delete"}  # can never be granted to other roles

_AGENT = {"access.web", "access.app", "leads.claim", "pipeline.board", "calls.office_line", "calls.sim_record", "whatsapp.send", "whatsapp.personal",
          "documents.share", "leaderboard.view"}
_MANAGER = (_AGENT - {"leads.claim"}) | {"leads.view_all", "leads.assign", "leads.view_phone", "recordings.view_all", "whatsapp.view_all", "reports.view",
                     "reports.export", "attendance.view", "settings.view", "leads.import", "leads.export", "projects.manage"}
DEFAULTS = {"admin": set(PERMISSIONS), "manager": _MANAGER, "agent": _AGENT}

_cache = {"at": 0.0, "map": {}}


def invalidate():
    _cache["at"] = 0.0


def role_perms(role: str) -> set:
    if role == "admin":
        return set(PERMISSIONS)
    if time.time() - _cache["at"] > 5:
        from .models import RolePermission
        m = {r: set(DEFAULTS[r]) for r in ROLES}
        try:
            for rp in RolePermission.objects.all():
                if rp.role in m and rp.perm in PERMISSIONS and rp.perm not in ADMIN_ONLY:
                    (m[rp.role].add if rp.allowed else m[rp.role].discard)(rp.perm)
        except Exception:
            pass
        _cache["map"], _cache["at"] = m, time.time()
    return _cache["map"].get(role, set())
