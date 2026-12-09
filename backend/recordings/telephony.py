"""Exotel click-to-call + recording ingestion.

Flow: agent presses "Call via office line" -> we ask Exotel to ring the agent's phone, then bridge the
customer. Exotel records both sides (dual channel) and, when the call ends, POSTs a status callback to
/webhooks/telephony/?secret=... . We download the recording and store it in our own S3 bucket.
"""
import logging
from urllib.parse import urlparse

import requests
from django.conf import settings
from core.dynamic import conf
from django.utils import timezone

from . import storage

log = logging.getLogger(__name__)
ALLOWED_RECORDING_HOSTS = (".exotel.com",)


def configured() -> bool:
    return all([conf.EXOTEL_SID, conf.EXOTEL_API_KEY, conf.EXOTEL_API_TOKEN,
                conf.EXOTEL_CALLER_ID, conf.TELEPHONY_WEBHOOK_SECRET])


def _base():
    return f"https://{conf.EXOTEL_SUBDOMAIN}/v1/Accounts/{conf.EXOTEL_SID}"


def start_call(agent_phone: str, customer_phone: str, callback_url: str) -> str:
    """Returns the provider call SID."""
    r = requests.post(
        f"{_base()}/Calls/connect.json",
        auth=(conf.EXOTEL_API_KEY, conf.EXOTEL_API_TOKEN),
        data={
            "From": agent_phone, "To": customer_phone, "CallerId": conf.EXOTEL_CALLER_ID,
            "Record": "true", "RecordingChannels": "dual",
            "StatusCallback": callback_url, "StatusCallbackEvents[0]": "terminal",
        },
        timeout=15,
    )
    r.raise_for_status()
    return r.json()["Call"]["Sid"]


def fetch_recording(url: str) -> bytes:
    host = (urlparse(url).hostname or "").lower()
    if urlparse(url).scheme != "https" or not host.endswith(ALLOWED_RECORDING_HOSTS):
        raise ValueError("Recording URL host not allowed")  # blocks SSRF via forged callbacks
    with requests.get(url, auth=(conf.EXOTEL_API_KEY, conf.EXOTEL_API_TOKEN), timeout=60, stream=True) as r:
        r.raise_for_status()
        data = r.raw.read(settings.RECORDING_MAX_BYTES + 1, decode_content=True)
    if not data or len(data) > settings.RECORDING_MAX_BYTES:
        raise ValueError("Recording empty or too large")
    return data


def store(key: str, data: bytes, content_type: str):
    extra = {"ServerSideEncryption": "aws:kms", "SSEKMSKeyId": conf.S3_KMS_KEY_ID} if conf.S3_KMS_KEY_ID \
        else {"ServerSideEncryption": "AES256"}
    return storage.s3().put_object(Bucket=conf.S3_BUCKET, Key=key, Body=data, ContentType=content_type, **extra)


def now():
    return timezone.now()
