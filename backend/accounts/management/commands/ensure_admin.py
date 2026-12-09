import os

from django.core.management.base import BaseCommand

from accounts.models import User


class Command(BaseCommand):
    help = "Create the first admin from ADMIN_EMAIL / ADMIN_PASSWORD (only if no admin exists yet)."

    def handle(self, *a, **o):
        if User.objects.filter(role="admin").exists():
            return
        email, pw = os.environ.get("ADMIN_EMAIL", ""), os.environ.get("ADMIN_PASSWORD", "")
        if not email or len(pw) < 12:
            self.stdout.write("No admin yet. Set ADMIN_EMAIL and ADMIN_PASSWORD (12+ chars) and restart.")
            return
        User.objects.create_user(email=email, password=pw, name=os.environ.get("ADMIN_NAME", "Admin"), role="admin", is_staff=True)
        self.stdout.write(f"Created admin {email}")
