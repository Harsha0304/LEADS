from django.db import migrations


class Migration(migrations.Migration):
    """Leads are no longer assigned automatically: agents claim them or a manager assigns them."""

    dependencies = [
        ("automation", "0003_automationsettings_last_cycle_at_and_more"),
    ]

    operations = [
        migrations.RemoveField(model_name="automationsettings", name="assignment_mode"),
        migrations.RemoveField(model_name="automationsettings", name="claim_timeout_minutes"),
    ]
