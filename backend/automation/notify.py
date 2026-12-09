from accounts.models import User

from .models import Notification


def active_agents():
    return User.objects.filter(role=User.Role.AGENT, is_active=True)


def active_managers():
    return User.objects.filter(role__in=[User.Role.MANAGER, User.Role.ADMIN], is_active=True)


def notify(users, kind, title, body="", lead=None):
    Notification.objects.bulk_create([
        Notification(user=u, kind=kind, title=title[:160], body=body[:300], lead=lead) for u in users
    ])
