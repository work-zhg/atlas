from __future__ import annotations

from collections.abc import Iterator, Sequence
from typing import Any, Protocol

from ..settings import KnowledgeSettings

__all__ = ["FileStorage", "S3FileStorage", "StorageNotConfigured", "make_storage"]

_DELETE_BATCH = 1000


class StorageNotConfigured(RuntimeError):
    pass


class FileStorage(Protocol):
    def put(self, key: str, data: bytes, content_type: str | None = None) -> None: ...
    def get(self, key: str) -> bytes: ...
    def delete_prefixes(self, prefixes: Sequence[str]) -> int: ...


class S3FileStorage:
    def __init__(self, client: Any, bucket: str) -> None:
        self._s3 = client
        self._bucket = bucket

    def put(self, key: str, data: bytes, content_type: str | None = None) -> None:
        extra = {"ContentType": content_type} if content_type else {}
        self._s3.put_object(Bucket=self._bucket, Key=key, Body=data, **extra)

    def get(self, key: str) -> bytes:
        return self._s3.get_object(Bucket=self._bucket, Key=key)["Body"].read()

    def delete_prefixes(self, prefixes: Sequence[str]) -> int:
        keys = [key for prefix in prefixes for key in self._keys(prefix)]
        for i in range(0, len(keys), _DELETE_BATCH):
            self._s3.delete_objects(
                Bucket=self._bucket,
                Delete={
                    "Objects": [{"Key": k} for k in keys[i : i + _DELETE_BATCH]],
                    "Quiet": True,
                },
            )
        return len(keys)

    def _keys(self, prefix: str) -> Iterator[str]:
        token: str | None = None
        while True:
            kwargs: dict[str, Any] = {"Bucket": self._bucket, "Prefix": prefix, "MaxKeys": 1000}
            if token:
                kwargs["ContinuationToken"] = token
            page = self._s3.list_objects_v2(**kwargs)
            yield from (item["Key"] for item in page.get("Contents", ()))
            token = page.get("NextContinuationToken")
            if not page.get("IsTruncated") or not token:
                return


def make_storage(settings: KnowledgeSettings) -> S3FileStorage:
    if not settings.storage_configured:
        raise StorageNotConfigured("没有配置对象存储（OSS_BUCKET / ATLAS_KB_OSS_BUCKET）")

    from atlas_objectstore import make_s3_client

    client = make_s3_client(
        login=settings.oss_login,
        endpoint=settings.oss_endpoint,
        region=settings.oss_region,
        addressing_style=settings.oss_addressing_style,
    )
    return S3FileStorage(client, settings.oss_bucket or "")
