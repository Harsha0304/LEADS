from django.conf import settings
from django.db import models


class WorkSession(models.Model):
    """One continuous stretch of work: opened at login, kept alive by heartbeats, closed on logout or timeout."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="work_sessions")
    login_at = models.DateTimeField(db_index=True)
    last_seen = models.DateTimeField()
    logout_at = models.DateTimeField(null=True, blank=True)
    end_reason = models.CharField(max_length=12, blank=True)  # logout | timeout
    ip = models.GenericIPAddressField(null=True, blank=True)
    device = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ["-login_at"]
        indexes = [models.Index(fields=["user", "login_at"])]

    @property
    def end(self):
        return self.logout_at or self.last_seen

    @property
    def seconds(self) -> int:
        return max(0, int((self.end - self.login_at).total_seconds()))


class LocationPing(models.Model):
    """Only recorded while an admin has switched tracking on for that user (and the user's browser allows it)."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="pings")
    session = models.ForeignKey(WorkSession, null=True, on_delete=models.SET_NULL, related_name="pings")
    lat = models.DecimalField(max_digits=9, decimal_places=6)
    lng = models.DecimalField(max_digits=9, decimal_places=6)
    accuracy = models.FloatField(null=True, blank=True)
    at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-at"]
        indexes = [models.Index(fields=["user", "at"])]
