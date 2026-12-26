import random
from datetime import timedelta

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from accounts.models import User
from automation.models import AutomationSettings, CampaignRule, IncentivePlan, Notification
from leads.models import Activity, FollowUp, Lead, LeadSource
from leads.services import change_status, ingest_lead
from whatsapp.models import WhatsAppMessage, WhatsAppTemplate

PASSWORD = "DemoPass#2026"  # local demo only; command refuses to run unless DJANGO_DEBUG=1
NAMES = ["Ravi Kumar", "Asha Nair", "Meena Iyer", "Suresh Babu", "Priya Raman", "Karthik S", "Divya Menon", "Arun Prakash",
         "Lakshmi N", "Vikram Rao", "Sana Khan", "Mohan Das", "Anita Joshi", "Rahul Verma", "Deepa Pillai", "Naveen R",
         "Kavya Shetty", "Ganesh M", "Pooja Sharma", "Imran Ali", "Nisha Patel", "Harish B", "Tara Menon", "Yusuf Sheikh",
         "Bindu Nair", "Sandeep K", "Revathi S", "Faisal Khan", "Geetha R", "Omkar Joshi"]
CITIES = ["Chennai", "Bengaluru", "Coimbatore", "Hyderabad", "Kochi"]
INTERESTS = ["2BHK Apartment", "3BHK Apartment", "Villa Plot", "Commercial Space"]
CAMPAIGNS = ["Diwali Villa Launch", "Green Meadows 3BHK", "Prime Plots OMR", "Metro Edge Apartments"]
NOTES = ["Wants a site visit this weekend.", "Asked for price list on WhatsApp.", "Budget is a concern, call back later.",
         "Phone not reachable.", "Interested in loan assistance.", "Comparing with another builder.", "Spouse to visit next week."]
CHAT = ["Hi, I saw your ad. What's the price for the 3BHK?", "Is there a site visit this Saturday?", "Can you share the brochure?",
        "What are the loan options?", "Thanks, will discuss with family."]


class Command(BaseCommand):
    help = "Create demo users and leads for local development (DJANGO_DEBUG=1 only)."

    def handle(self, *a, **o):
        if not settings.DEBUG:
            raise CommandError("Refusing to seed demo data when DEBUG is off.")
        random.seed(11)
        users = {}
        specs = [("admin@demo.test", "Admin", "admin"), ("manager@demo.test", "Maya Manager", "manager"),
                 ("agent1@demo.test", "Arjun Agent", "agent"), ("agent2@demo.test", "Bhavna Agent", "agent"),
                 ("agent3@demo.test", "Charan Agent", "agent"), ("agent4@demo.test", "Divya Agent", "agent")]
        for email, name, role in specs:
            u, _ = User.objects.get_or_create(email=email, defaults={"name": name, "role": role, "is_staff": role == "admin", "phone": "9000000000"})
            u.set_password(PASSWORD)
            u.save()
            users[email] = u
        agents = [u for u in users.values() if u.role == "agent"]

        from attendance.models import LocationPing, WorkSession
        if not WorkSession.objects.exists():
            now0 = timezone.now()
            for ag in agents + [users["manager@demo.test"]]:
                for d in range(1, 8):
                    start = (now0 - timedelta(days=d)).replace(hour=9, minute=random.randint(0, 40), second=0, microsecond=0)
                    end = start + timedelta(hours=random.randint(7, 9), minutes=random.randint(0, 50))
                    WorkSession.objects.create(user=ag, login_at=start, last_seen=end, logout_at=end, end_reason="logout")
                WorkSession.objects.create(user=ag, login_at=now0 - timedelta(minutes=random.randint(20, 200)), last_seen=now0 - timedelta(minutes=1))
            tracked = agents[0]
            tracked.track_location = True
            tracked.save()
            lat, lng = 13.0827, 80.2707  # Chennai
            for i in range(14):
                lat += random.uniform(-0.004, 0.005); lng += random.uniform(-0.004, 0.005)
                p = LocationPing.objects.create(user=tracked, lat=round(lat, 6), lng=round(lng, 6), accuracy=25)
                LocationPing.objects.filter(pk=p.pk).update(at=now0 - timedelta(minutes=(14 - i) * 12))

        welcome, _ = WhatsAppTemplate.objects.get_or_create(name="welcome_enquiry", language="en", defaults=dict(
            label="Welcome – thanks for your enquiry", purpose="welcome", variables=["first_name", "campaign"],
            body="Hi {{1}}, thanks for your interest in {{2}}! One of our property advisors will call you shortly."))
        villa, _ = WhatsAppTemplate.objects.get_or_create(name="villa_launch", language="en", defaults=dict(
            label="Villa launch – brochure", purpose="welcome", variables=["first_name"],
            body="Hi {{1}}, here's the brochure for our new villa plots. Reply YES to book a free site visit."))
        nudge, _ = WhatsAppTemplate.objects.get_or_create(name="followup_nudge", language="en", defaults=dict(
            label="Gentle follow-up", purpose="nudge", variables=["first_name", "agent"],
            body="Hi {{1}}, just checking in. {{2}} from CS Promoters is happy to answer any questions."))
        CampaignRule.objects.get_or_create(keyword="villa", defaults={"template": villa})
        cfg = AutomationSettings.get()
        cfg.welcome_template, cfg.nudge_template = welcome, nudge
        cfg.save()
        IncentivePlan.objects.update_or_create(pk=1, defaults=dict(per_won=2000, per_site_visit=200, percent_of_deal=0.5,
                                                                 bonus_wins_threshold=4, bonus_amount=5000))

        sources = [LeadSource.objects.get_or_create(name=n, defaults={"kind": k})[0]
                   for n, k in [("Meta Lead Ads", "meta"), ("Google Ads", "google"), ("Website form", "website"), ("WhatsApp", "manual")]]
        if Lead.objects.exists():
            self.stdout.write("Leads already exist; users + settings refreshed only.")
            return
        now = timezone.now()
        bias = [0.38, 0.27, 0.2, 0.15]  # unequal agent performance so the leaderboard is interesting
        for i, name in enumerate(NAMES):
            src = random.choice(sources[:3])
            lead, _ = ingest_lead(source=src, name=name, phone=f"98{random.randint(10000000, 99999999)}", city=random.choice(CITIES),
                                  interest=random.choice(INTERESTS), budget=random.choice(["50-70L", "80L-1Cr", "1-1.5Cr"]),
                                  campaign=random.choice(CAMPAIGNS))
            age = timedelta(days=random.randint(0, 25), hours=random.randint(0, 20))
            agent = random.choices(agents, weights=bias)[0]
            Lead.objects.filter(pk=lead.pk).update(created_at=now - age, assigned_to=agent, assigned_at=now - age + timedelta(minutes=1))
            lead.refresh_from_db()
            if i % 9 == 8:  # a few leads still waiting to be assigned
                Lead.objects.filter(pk=lead.pk).update(assigned_to=None, assigned_at=None, created_at=now - timedelta(minutes=random.randint(2, 8)))
                continue
            first = now - age + timedelta(minutes=random.choice([3, 8, 14, 25, 50, 120]))
            Lead.objects.filter(pk=lead.pk).update(first_contact_at=first)
            Activity.objects.create(lead=lead, user=agent, kind="call", body=random.choice(NOTES))
            roll = random.random()
            target = "won" if roll < 0.2 else "negotiation" if roll < 0.32 else "site_visit" if roll < 0.5 else \
                "interested" if roll < 0.65 else "contacted" if roll < 0.78 else "unreachable" if roll < 0.88 else "lost" if roll < 0.95 else "new"
            if target != "new":
                if target in ("won", "negotiation"):
                    Activity.objects.create(lead=lead, user=agent, kind="call", body="Visited the site", status_after="site_visit")
                Activity.objects.create(lead=lead, user=agent, kind="call", body=random.choice(NOTES), status_after=target)
                change_status(lead, target, random.choice([4500000, 6200000, 7800000, 9500000]) if target == "won" else None)
                if target == "won":
                    Lead.objects.filter(pk=lead.pk).update(won_at=now - timedelta(days=random.randint(0, 20)))
            if target not in ("won", "lost") and i % 2 == 0:
                due = now + timedelta(hours=random.randint(-30, 48))
                FollowUp.objects.create(lead=lead, agent=agent, due_at=due, note="Call back")
                Lead.objects.filter(pk=lead.pk).update(next_followup_at=due)
            if i % 3 == 0:  # WhatsApp thread through the shared company number
                t = now - timedelta(hours=random.randint(1, 40))
                WhatsAppMessage.objects.create(lead=lead, direction="out", kind="template", template_name="welcome_enquiry", state="read", automated=True,
                                               body=f"Hi {name.split()[0]}, thanks for your interest in {lead.campaign}! One of our property advisors will call you shortly.")
                WhatsAppMessage.objects.create(lead=lead, direction="in", kind="text", body=random.choice(CHAT), state="received")
                WhatsAppMessage.objects.create(lead=lead, direction="out", kind="text", body="Sure! Sharing the details now.", sent_by=agent, state="delivered")
                Lead.objects.filter(pk=lead.pk).update(last_inbound_at=t, wa_unread=random.choice([0, 0, 1, 2]))
        for ag in agents[:2]:
            Notification.objects.create(user=ag, kind="new_lead", title="Lead assigned to you: Sample", body="3BHK · Chennai")
        self.stdout.write(self.style.SUCCESS(
            f"Seeded {Lead.objects.count()} leads. Logins: admin@demo.test / manager@demo.test / agent1@demo.test (password {PASSWORD})"))
