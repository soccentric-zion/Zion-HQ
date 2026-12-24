"""Object storage as HQ itself uses it. Blocking: call from a worker thread.
URLs for devices and browsers are made in storage.py."""

from collections.abc import Iterator
from functools import lru_cache

import boto3
from botocore.exceptions import ClientError

from app.config import get_settings

_CHUNK = 4 * 1024 * 1024


@lru_cache
def _client():
    settings = get_settings()
    return boto3.client(
        "s3",
        endpoint_url=settings.s3_endpoint_url,
        aws_access_key_id=settings.s3_access_key,
        aws_secret_access_key=settings.s3_secret_key,
        region_name=settings.s3_region,
    )


def size(key: str) -> int | None:
    """Bytes stored under `key`, or None if there is nothing."""
    try:
        head = _client().head_object(Bucket=get_settings().s3_bucket, Key=key)
    except ClientError as exc:
        if exc.response["ResponseMetadata"]["HTTPStatusCode"] == 404:
            return None
        raise
    return head["ContentLength"]


def copy(source: str, target: str) -> None:
    bucket = get_settings().s3_bucket
    _client().copy_object(
        Bucket=bucket, Key=target, CopySource={"Bucket": bucket, "Key": source}
    )


def delete(key: str) -> None:
    _client().delete_object(Bucket=get_settings().s3_bucket, Key=key)


def chunks(key: str) -> Iterator[bytes]:
    body = _client().get_object(Bucket=get_settings().s3_bucket, Key=key)["Body"]
    try:
        yield from body.iter_chunks(_CHUNK)
    finally:
        body.close()
