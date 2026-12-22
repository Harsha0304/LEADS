"""All S3 access lives here. Bucket is private; clients only ever get short-lived presigned URLs."""
import logging
import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError, ConnectTimeoutError, EndpointConnectionError, NoCredentialsError, ParamValidationError, ReadTimeoutError
from django.conf import settings
from core.dynamic import conf

log = logging.getLogger(__name__)

_client = None
_sig = None

NOT_CONNECTED = ("Call recording storage is not connected yet. An admin must connect Amazon S3 under Integrations. "
                 "Recordings stay safe on the phone and upload by themselves once it is connected.")

_WRONG_REGION = "The bucket is in a different region. Correct the Region field."
_NO_ACCESS = ("The keys are valid but are not allowed to do this. The IAM user needs s3:PutObject and s3:GetObject on "
              "recordings/* and s3:ListBucket on the bucket.")
_NOT_FOUND = "Not found in storage. Check the bucket name and region."
_REASONS = {
    "InvalidAccessKeyId": "The access key ID is not valid.",
    "SignatureDoesNotMatch": "The secret access key is wrong.",
    "AccessDenied": _NO_ACCESS, "403": _NO_ACCESS,
    "NoSuchBucket": "Bucket not found. Check the bucket name and region.",
    "404": _NOT_FOUND, "NotFound": _NOT_FOUND, "NoSuchKey": _NOT_FOUND,
    "PermanentRedirect": _WRONG_REGION, "301": _WRONG_REGION, "AuthorizationHeaderMalformed": _WRONG_REGION,
    "IllegalLocationConstraintException": _WRONG_REGION,
    "ExpiredToken": "These AWS keys have expired. Create new ones.",
    "RequestTimeTooSkewed": "The server clock is out of step with AWS.",
    "SlowDown": "AWS is busy right now. Try again in a minute.", "ServiceUnavailable": "AWS is busy right now. Try again in a minute.",
    "NotImplemented": "This storage does not support server-side encryption. Use Amazon S3, or a storage that does.",
}


def configured() -> bool:
    """True once an admin has connected a bucket (Integrations > Amazon S3)."""
    return bool(conf.S3_BUCKET)


def reason(code: str) -> str:
    """What an S3 error code means for the admin."""
    return _REASONS.get(code) or f"Storage said: {code or 'an unknown error'}."


def explain(e: Exception) -> str:
    """Plain-language reason for a storage failure. Never contains keys or signed URLs."""
    if isinstance(e, ClientError):
        return reason(str(e.response.get("Error", {}).get("Code", "")))
    if isinstance(e, NoCredentialsError):
        return "No AWS keys are saved. Add the access key ID and the secret access key."
    if isinstance(e, (EndpointConnectionError, ConnectTimeoutError, ReadTimeoutError)):
        return "The server could not reach storage. Check the region, the custom endpoint and the server's internet access."
    if isinstance(e, ParamValidationError):
        return "The bucket name is not valid."
    return "Storage could not be reached."


def s3():
    """Client is rebuilt automatically when an admin changes the S3 settings in the UI."""
    global _client, _sig
    sig = (conf.AWS_REGION, conf.S3_ENDPOINT_URL, conf.AWS_ACCESS_KEY_ID, conf.AWS_SECRET_ACCESS_KEY)
    if _client is None or sig != _sig:
        kw = {"aws_access_key_id": conf.AWS_ACCESS_KEY_ID, "aws_secret_access_key": conf.AWS_SECRET_ACCESS_KEY} if conf.AWS_ACCESS_KEY_ID and conf.AWS_SECRET_ACCESS_KEY else {}
        _client = boto3.client("s3", region_name=conf.AWS_REGION or "ap-south-1", endpoint_url=conf.S3_ENDPOINT_URL or None,
                               config=Config(signature_version="s3v4", s3={"addressing_style": "virtual"},
                                             connect_timeout=8, read_timeout=30, retries={"max_attempts": 2}), **kw)
        _sig = sig
    return _client


def _sse_fields():
    if conf.S3_KMS_KEY_ID:
        return {"x-amz-server-side-encryption": "aws:kms", "x-amz-server-side-encryption-aws-kms-key-id": conf.S3_KMS_KEY_ID}
    return {"x-amz-server-side-encryption": "AES256"}


def presign_upload(key: str, content_type: str, max_bytes: int | None = None):
    """Presigned POST: S3 itself rejects wrong content-type, oversize files, or a different key."""
    fields = {"Content-Type": content_type, **_sse_fields()}
    conditions = [
        {"Content-Type": content_type},
        ["content-length-range", 1, max_bytes or settings.RECORDING_MAX_BYTES],
        *({k: v} for k, v in _sse_fields().items()),
    ]
    return s3().generate_presigned_post(
        conf.S3_BUCKET, key, Fields=fields, Conditions=conditions, ExpiresIn=settings.PRESIGN_UPLOAD_SECONDS
    )


def head(key: str):
    return s3().head_object(Bucket=conf.S3_BUCKET, Key=key)


def delete(key: str) -> bool:
    """Remove one recording file. False when S3 is not connected or refuses (the app's AWS user often has no
    s3:DeleteObject, and Object Lock keeps locked files); the caller still removes the app's entry."""
    if not key or not configured():
        return False
    try:
        s3().delete_object(Bucket=conf.S3_BUCKET, Key=key)
        return True
    except Exception as e:  # noqa: BLE001 - any S3 failure means "file kept", never a failed delete in the app
        log.warning("could not delete recording file: %s", e.__class__.__name__)
        return False


def presign_download(key: str, content_type: str, filename: str = "", expires: int | None = None):
    disp = "inline"
    if filename:  # ASCII-only name so every phone's browser saves it sensibly
        safe = "".join(c if c.isalnum() or c in " ._-()" else "_" for c in filename)[:120].strip() or "file"
        disp = f'inline; filename="{safe}"'
    return s3().generate_presigned_url(
        "get_object",
        Params={"Bucket": conf.S3_BUCKET, "Key": key, "ResponseContentType": content_type,
                "ResponseContentDisposition": disp},
        ExpiresIn=expires or settings.PRESIGN_DOWNLOAD_SECONDS,
    )
