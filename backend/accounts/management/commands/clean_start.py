"""Wipe test/demo data so the client starts clean, keeping one admin and all configuration.

    CLEAN_START=preview            -> only prints what would be deleted and kept
    CLEAN_START=apply-<anything>   -> deletes, once per value (recorded in the audit log)
    ADMIN_EMAIL / ADMIN_PASSWORD   -> the one user that remains (password needed for apply)

Deleted: leads (with their activities, follow-ups, shares), WhatsApp messages, call logs and recording
entries, notifications, attendance and location history, login-lockout records, and every user except
ADMIN_EMAIL. Kept: lead sources, projects and brochures, WhatsApp templates and quick messages, campaign
rules, automation and incentive settings, role permissions, integrations (keys), and the audit log.
Recording audio already in S3 is not touched (the app's AWS user cannot delete)."""
import os

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from accounts.models import User
from attendance.models import LocationPing, WorkSession
from automation.models import CampaignRule, Notification
from core.models import AuditLog
from leads.models import Activity, FollowUp, Lead, LeadSource
from projects.models import DocumentShare, Project
from recordings.models import CallLog, Recording
from whatsapp.models import QuickMessage, WhatsAppMessage, WhatsAppTemplate

ACTION = "system.clean_start"


def _axes_models():
    try:
        from axes.models import AccessAttempt, AccessFailureLog, AccessLog
        return [AccessAttempt, AccessLog, AccessFailureLog]
    except ImportError:  # older django-axes
        from axes.models import AccessAttempt, AccessLog
        return [AccessAttempt, AccessLog]


class Command(BaseCommand):
    help = __doc__

    def add_arguments(self, p):
        p.add_argument("--mode", help="preview or apply-<id> (default: the CLEAN_START env var)")

    def handle(self, *a, mode=None, **o):
        mode = (mode or os.environ.get("CLEAN_START", "")).strip()
        if not mode:
            return
        email = os.environ.get("ADMIN_EMAIL", "").strip().lower()
        if not email:
            raise CommandError("CLEAN_START is set but ADMIN_EMAIL is empty; nothing done.")
        others = User.objects.exclude(email__iexact=email)
        delete = [
            ("Leads", Lead.objects.all()), ("Lead activities", Activity.objects.all()), ("Follow-ups", FollowUp.objects.all()),
            ("Brochure links sent", DocumentShare.objects.all()), ("WhatsApp messages", WhatsAppMessage.objects.all()),
            ("Call logs", CallLog.objects.all()), ("Recording entries", Recording.objects.all()),
            ("Notifications", Notification.objects.all()), ("Work sessions", WorkSession.objects.all()),
            ("Location points", LocationPing.objects.all()),
        ]
        out = self.stdout.write
        out(f"CLEAN_START {mode}: keeping only {email}")
        for label, qs in delete:
            out(f"  delete {label}: {qs.count()}")
        out(f"  delete users ({others.count()}): " + ", ".join(f"{u.email} [{u.role}]" for u in others.order_by("email")))
        out("  keep lead sources: " + ", ".join(LeadSource.objects.values_list("name", flat=True)))
        out("  keep projects: " + (", ".join(Project.objects.values_list("name", flat=True)) or "none"))
        out("  keep WhatsApp templates: " + (", ".join(WhatsAppTemplate.objects.values_list("name", flat=True)) or "none"))
        out("  keep campaign rules: " + (", ".join(CampaignRule.objects.values_list("keyword", flat=True)) or "none"))
        out("  keep quick messages: " + (", ".join(QuickMessage.objects.values_list("title", flat=True)) or "none"))
        out("  keep integrations, automation/incentive settings, role permissions and the audit log")

        if not mode.startswith("apply-"):
            out("Preview only. Nothing was changed.")
            return
        if AuditLog.objects.filter(action=ACTION, meta__mode=mode).exists():
            out(f"{mode} was already applied earlier; nothing done.")
            return
        pw = os.environ.get("ADMIN_PASSWORD", "")
        if len(pw) < 12:
            raise CommandError("ADMIN_PASSWORD (12+ characters) is required to apply; nothing was deleted.")

        counts = {}
        with transaction.atomic():
            admin = User.objects.filter(email__iexact=email).first() or User(email=email, name="Admin")
            admin.role, admin.is_staff, admin.is_active = "admin", True, True
            admin.set_password(pw)
            admin.save()
            # children before parents: several tables protect leads/users from deletion
            for label, qs in [delete[i] for i in (6, 5, 4, 3, 7, 9, 8, 2, 1, 0)]:
                counts[label] = qs.delete()[0]
            counts["Users"] = others.delete()[0]
            for m in _axes_models():
                m.objects.all().delete()
            AuditLog.objects.create(user=admin, action=ACTION, object_type="system", meta={"mode": mode, "deleted": counts})
        out(self.style.SUCCESS(f"Done. Removed: {counts}. {email} is the only user and can sign in with the new password."))
