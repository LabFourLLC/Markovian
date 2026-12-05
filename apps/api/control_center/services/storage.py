from __future__ import annotations

import asyncio
from functools import lru_cache
from typing import Any

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

from control_center.config import get_settings


@lru_cache
def get_s3_client() -> Any:
    settings = get_settings()
    return boto3.client(
        "s3",
        endpoint_url=settings.s3_endpoint_url,
        region_name=settings.s3_region,
        aws_access_key_id=settings.s3_access_key,
        aws_secret_access_key=settings.s3_secret_key,
        use_ssl=settings.s3_use_ssl,
        config=Config(s3={"addressing_style": "path"},
                      signature_version="s3v4"),
    )


def _ensure_bucket_sync() -> None:
    settings = get_settings()
    client = get_s3_client()
    try:
        client.head_bucket(Bucket=settings.s3_bucket)
    except ClientError:
        client.create_bucket(Bucket=settings.s3_bucket)


async def ensure_artifact_bucket() -> None:
    await asyncio.to_thread(_ensure_bucket_sync)


async def check_artifact_storage() -> bool:
    def check() -> bool:
        try:
            get_s3_client().head_bucket(Bucket=get_settings().s3_bucket)
            return True
        except Exception:
            return False

    return await asyncio.to_thread(check)
