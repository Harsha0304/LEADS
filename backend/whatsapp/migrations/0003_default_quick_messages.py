from django.db import migrations

MESSAGES = [
    ("Introduction", "Hello {first_name}, this is {agent} from CS Promoters. Thank you for your enquiry about {project}. "
                     "When is a good time to talk? You can also reach me on this number."),
    ("Brochure", "Hello {first_name}, here is the {project} brochure as promised: {link}\nLet me know if you have any questions. - {agent}, CS Promoters"),
    ("Site visit", "Hello {first_name}, we would be happy to show you {project}. Which day suits you for a site visit? "
                   "We can arrange pick-up as well. - {agent}, CS Promoters"),
    ("Could not reach you", "Hello {first_name}, I tried calling you about {project} but could not reach you. "
                            "Please tell me a convenient time to call. - {agent}, CS Promoters"),
]


def add(apps, schema_editor):
    QuickMessage = apps.get_model("whatsapp", "QuickMessage")
    if not QuickMessage.objects.exists():
        QuickMessage.objects.bulk_create([QuickMessage(title=t, body=b) for t, b in MESSAGES])


class Migration(migrations.Migration):
    dependencies = [("whatsapp", "0002_quickmessage_whatsappmessage_channel")]
    operations = [migrations.RunPython(add, migrations.RunPython.noop)]
