import secrets

from django.db import migrations

NAMES = ["Manual entry", "Walk-in", "Phone enquiry", "Referral", "Hoarding / banner", "Site visit"]


def add(apps, schema_editor):
    LeadSource = apps.get_model("leads", "LeadSource")
    for n in NAMES:
        if not LeadSource.objects.filter(name=n).exists():
            LeadSource.objects.create(name=n, kind="manual", token=secrets.token_urlsafe(32))


class Migration(migrations.Migration):
    dependencies = [("leads", "0004_lead_project")]
    operations = [migrations.RunPython(add, migrations.RunPython.noop)]
