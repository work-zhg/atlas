from __future__ import annotations

from typing import Any

from botocore.exceptions import BotoCoreError, ClientError

__all__ = ["STORAGE_ERRORS", "head_or_none", "is_missing"]

STORAGE_ERRORS: tuple[type[Exception], ...] = (ClientError, BotoCoreError)

_MISSING = frozenset({"404", "NoSuchKey", "NotFound"})


def is_missing(exc: Exception) -> bool:
    return (
        isinstance(exc, ClientError)
        and str(exc.response.get("Error", {}).get("Code", "")) in _MISSING
    )


def head_or_none(s3: Any, bucket: str, key: str) -> dict[str, Any] | None:
    try:
        head: dict[str, Any] = s3.head_object(Bucket=bucket, Key=key)
    except ClientError as exc:
        if is_missing(exc):
            return None
        raise
    return head
