"""对象存储的错误：「没有这个对象」和「这次没问到」是两回事。

    没有      404 / NoSuchKey / NotFound —— 可以当成不存在
    没问到    超时、限流、没有权限、5xx —— 照常抛出。当成不存在会出事：移动文件时以为目标没人占，
              复制过去就把已有的文件盖掉了

★ 判断「有没有」只经过这里，别处不要自己接住 head_object / get_object 的异常。
"""

from __future__ import annotations

from typing import Any

from botocore.exceptions import BotoCoreError, ClientError

__all__ = ["STORAGE_ERRORS", "head_or_none", "is_missing"]

#: 对象存储出错时 SDK 抛的：回了错误（ClientError），或者根本没连上、超时（BotoCoreError）
STORAGE_ERRORS: tuple[type[Exception], ...] = (ClientError, BotoCoreError)

_MISSING = frozenset({"404", "NoSuchKey", "NotFound"})


def is_missing(exc: Exception) -> bool:
    return (
        isinstance(exc, ClientError)
        and str(exc.response.get("Error", {}).get("Code", "")) in _MISSING
    )


def head_or_none(s3: Any, bucket: str, key: str) -> dict[str, Any] | None:
    """对象的属性；没有这个对象给 None，问不到就抛。"""
    try:
        head: dict[str, Any] = s3.head_object(Bucket=bucket, Key=key)
    except ClientError as exc:
        if is_missing(exc):
            return None
        raise
    return head
