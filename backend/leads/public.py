"""Pages customers reach without signing in:
- /api/public/forms/<token>/  the enquiry form behind https://<site>/f/<token> (an ad's landing page)
- /api/public/d/<token>/      a brochure link an agent sent (counts the open, then redirects to the file)
Both are throttled per IP and reveal nothing about other leads."""
from django.http import HttpResponse
from rest_framework.decorators import api_view, authentication_classes, permission_classes, throttle_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle

from core import audit

from .models import LeadSource
from .services import ingest_lead


class FormThrottle(AnonRateThrottle):
    scope = "intake"


UTM = ("utm_source", "utm_medium", "utm_campaign", "utm_content", "utm_term", "fbclid", "gclid")


@api_view(["GET", "POST"])
@authentication_classes([])
@permission_classes([AllowAny])
@throttle_classes([FormThrottle])
def form(request, token):
    from projects.models import Project

    src = LeadSource.objects.filter(token=token, kind=LeadSource.Kind.WEBSITE, is_active=True).first()
    if not src:
        return Response({"detail": "This form is no longer available."}, status=404)
    if request.method == "GET":
        return Response({"name": src.name, "projects": list(Project.objects.filter(is_active=True).exclude(status="sold_out")
                                                           .values("id", "name", "location"))})
    d = request.data
    if d.get("website_hp"):  # honeypot: bots fill it, people never see it
        return Response({"ok": True}, status=201)
    if str(d.get("consent")) not in ("1", "true", "True"):
        return Response({"detail": "Please agree to be contacted so we can call you back."}, status=400)
    if sum(c.isdigit() for c in str(d.get("phone", ""))) < 10:
        return Response({"detail": "Please enter a valid mobile number."}, status=400)
    project = Project.objects.filter(pk=d.get("project"), is_active=True).first() if str(d.get("project", "")).isdigit() else None
    utm = {k: str(d.get(k, ""))[:200] for k in UTM if d.get(k)}
    try:
        ingest_lead(source=src, name=str(d.get("name", "")).strip(), phone=str(d.get("phone", "")), email=str(d.get("email", "")).strip(),
                    city=str(d.get("city", "")).strip(), budget=str(d.get("budget", "")).strip(),
                    interest=project.name if project else str(d.get("interest", "")).strip(), project=project,
                    message=str(d.get("message", ""))[:2000], campaign=utm.get("utm_campaign", ""),
                    raw={"form": src.name, "consent": True, **utm})
    except ValueError:
        return Response({"detail": "Please enter a valid mobile number."}, status=400)
    audit.log(request, "intake.public_form", src)
    return Response({"ok": True}, status=201)


@api_view(["GET"])
@authentication_classes([])
@permission_classes([AllowAny])
@throttle_classes([FormThrottle])
def shared_document(request, token):
    from projects.views import open_share

    url = open_share(request, token)
    if not url:
        return HttpResponse("This link has expired or was switched off. Please ask your contact at CS Promoters for a new one.",
                            status=410, content_type="text/plain; charset=utf-8")
    r = HttpResponse(status=302)
    r["Location"] = url
    r["Cache-Control"] = "no-store"
    return r
