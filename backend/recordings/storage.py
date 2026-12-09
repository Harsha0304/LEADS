"""All S3 access lives here. Bucket is private; clients only ever get short-lived presigned URLs."""
import boto3
from botocore.config import Config
from django.conf import settings
from core.dynamic import conf

_client = None
_sig = None


def s3():
    """Client is rebuilt automatically when an admin changes the S3 settings in the UI."""
    global _client, _sig
    sig = (conf.AWS_REGION, conf.S3_ENDPOINT_URL, conf.AWS_ACCESS_KEY_ID, conf.AWS_SECRET_ACCESS_KEY)
    if _client is None or sig != _sig:
        kw = {"aws_access_key_id": conf.AWS_ACCESS_KEY_ID, "aws_secret_access_key": conf.AWS_SECRET_ACCESS_KEY} if conf.AWS_ACCESS_KEY_ID and conf.AWS_SECRET_ACCESS_KEY else {}
        _client = boto3.client("s3", region_name=conf.AWS_REGION or "ap-south-1", endpoint_url=conf.S3_ENDPOINT_URL or None,
                               config=Config(signature_version="s3v4", s3={"addressing_style": "virtual"}), **kw)
        _sig = sig
    return _client


def _sse_fields():
    if conf.S3_KMS_KEY_ID:
        return {"x-amz-server-side-encryption": "aws:kms", "x-amz-server-side-encryption-aws-kms-key-id": conf.S3_KMS_KEY_ID}
    return {"x-amz-server-side-encryption": "AES256"}


def presign_upload(key: str, content_type: str):
    """Presigned POST: S3 itself rejects wrong content-type, oversize files, or a different key."""
    fields = {"Content-Type": content_type, **_sse_fields()}
    conditions = [
        {"Content-Type": content_type},
        ["content-length-range", 1, settings.RECORDING_MAX_BYTES],
        *({k: v} for k, v in _sse_fields().items()),
    ]
    return s3().generate_presigned_post(
        conf.S3_BUCKET, key, Fields=fields, Conditions=conditions, ExpiresIn=settings.PRESIGN_UPLOAD_SECONDS
    )


def head(key: str):
    return s3().head_object(Bucket=conf.S3_BUCKET, Key=key)


def presign_download(key: str, content_type: str):
    return s3().generate_presigned_url(
        "get_object",
        Params={"Bucket": conf.S3_BUCKET, "Key": key, "ResponseContentType": content_type,
                "ResponseContentDisposition": "inline"},
        ExpiresIn=settings.PRESIGN_DOWNLOAD_SECONDS,
    )
