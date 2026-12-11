"""BDMS runs `manage.py seed_live` after migrating on every deploy. It does nothing unless the server's
.env asks for something: CLEAN_START (see clean_start), or ADMIN_EMAIL/ADMIN_PASSWORD when no admin exists."""
from django.core.management import call_command
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = __doc__

    def handle(self, *a, **o):
        call_command("ensure_admin")
        call_command("clean_start")
