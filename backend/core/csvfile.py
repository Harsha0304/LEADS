"""CSV downloads that are safe to open in a spreadsheet."""
import csv

from django.http import HttpResponse


def safe(v):
    """Neutralise spreadsheet formula injection in exported text."""
    s = "" if v is None else str(v)
    return "'" + s if s[:1] in ("=", "+", "-", "@") else s


def csv_response(name, header, rows, bom=False):
    """bom=True marks the file as UTF-8, so Excel shows names in Indian languages correctly."""
    resp = HttpResponse(content_type="text/csv; charset=utf-8" if bom else "text/csv")
    resp["Content-Disposition"] = f'attachment; filename="{name}"'
    if bom:
        resp.write("\ufeff")
    w = csv.writer(resp)
    w.writerow(header)
    for r in rows:
        w.writerow([safe(c) for c in r])
    return resp
