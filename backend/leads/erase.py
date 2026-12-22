"""Permanent deletes, for admins only (permission "records.delete", which no other role can be given).

Leads and recordings are otherwise kept as evidence, so these are the only ways to remove them. Several tables
protect a lead from being deleted by accident (calls, recordings, WhatsApp messages), so the children go first.
Recording audio is removed from S3 when the storage keys allow it; when they don't, the file stays in the bucket
and the caller is told how many files were kept."""
from django.db import transaction

from recordings import storage
from recordings.models import CallLog, Recording


def delete_recordings(qs) -> dict:
    """Delete these recording entries and, where S3 allows it, their audio files."""
    recs = list(qs)
    kept = sum(0 if storage.delete(r.s3_key) else 1 for r in recs)
    Recording.objects.filter(pk__in=[r.pk for r in recs]).delete()
    return {"recordings": len(recs), "files_kept": kept}


def delete_lead(lead) -> dict:
    """Delete a lead with everything attached to it. Returns what was removed."""
    from whatsapp.models import WhatsAppMessage

    with transaction.atomic():
        out = delete_recordings(Recording.objects.filter(lead=lead))
        out["calls"] = CallLog.objects.filter(lead=lead).delete()[0]
        out["whatsapp_messages"] = WhatsAppMessage.objects.filter(lead=lead).delete()[0]
        out["followups"] = lead.followups.count()
        out["activities"] = lead.activities.count()
        lead.delete()  # activities, follow-ups, brochure links, notifications and external ids cascade
    return out
