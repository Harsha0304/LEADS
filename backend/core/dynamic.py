"""`conf.NAME` returns the value an admin saved in the UI, falling back to the environment/settings.
Short cache (per worker process) so changes apply within seconds on every worker. invalidate() only clears
the calling process's copy, so the admin Integrations screen and its Test connection call it first and
never show or test a stale copy."""
import time

from django.conf import settings

from .crypto import decrypt

_cache = {"at": 0.0, "vals": {}}
TTL = 8


def invalidate():
    _cache["at"] = 0.0


def _db():
    if time.time() - _cache["at"] > TTL:
        from .models import IntegrationSetting
        try:
            _cache["vals"] = {r.key: decrypt(r.value_encrypted) for r in IntegrationSetting.objects.all()}
        except Exception:  # table not migrated yet
            _cache["vals"] = {}
        _cache["at"] = time.time()
    return _cache["vals"]


class _Conf:
    def __getattr__(self, name):
        v = _db().get(name)
        return v if v else getattr(settings, name, "")

    def source(self, name) -> str:
        return "ui" if _db().get(name) else ("env" if getattr(settings, name, "") else "")


conf = _Conf()
