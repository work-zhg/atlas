from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator
from dataclasses import dataclass
from datetime import datetime
from typing import IO, Any, Protocol
from uuid import UUID

from atlas_tenancy import TenantNaming
from botocore.exceptions import ClientError

__all__ = ["ContentKeys", "ContentStore", "S3ContentStore", "StoredFile"]

FOLDER = "_wiki"
CHUNK = 256 * 1024
_DELETE_BATCH = 1000
_MISSING = {"404", "NoSuchKey", "NotFound"}


class ContentKeys:
    @staticmethod
    def tree(project: UUID, commit_id: str) -> str:
        return TenantNaming.object_prefix(FOLDER, "tree", str(project), f"{commit_id}.json")

    @staticmethod
    def blob(blob_id: str, what: str) -> str:
        return TenantNaming.object_prefix(FOLDER, "blob", blob_id, what)

    @staticmethod
    def staged(uid: str, name: str) -> str:
        return TenantNaming.object_prefix(FOLDER, "staged", uid, name)

    @staticmethod
    def staged_of(tenant_uuid: UUID) -> str:
        return f"{tenant_uuid}/{FOLDER}/staged/"

    @staticmethod
    def tenant(tenant_uuid: UUID) -> str:
        return f"{tenant_uuid}/{FOLDER}/"


@dataclass(frozen=True)
class StoredFile:
    size: int
    chunks: AsyncGenerator[bytes]


class ContentStore(Protocol):
    async def get(self, key: str) -> bytes | None: ...

    async def open(self, key: str) -> StoredFile | None: ...

    async def size(self, key: str) -> int | None: ...

    async def put(self, key: str, body: bytes | IO[bytes]) -> None: ...

    async def delete(self, key: str) -> None: ...

    async def purge(
        self, prefix: str, limit: int, *, before: datetime | None = None
    ) -> tuple[int, bool]: ...


def _missing(exc: ClientError) -> bool:
    return str(exc.response.get("Error", {}).get("Code")) in _MISSING


class S3ContentStore:
    def __init__(self, client: Any, bucket: str) -> None:
        self._s3 = client
        self._bucket = bucket

    async def _get_object(self, key: str) -> Any:
        try:
            return await asyncio.to_thread(self._s3.get_object, Bucket=self._bucket, Key=key)
        except ClientError as exc:
            if _missing(exc):
                return None
            raise

    async def get(self, key: str) -> bytes | None:
        found = await self._get_object(key)
        return None if found is None else await asyncio.to_thread(found["Body"].read)

    async def open(self, key: str) -> StoredFile | None:
        found = await self._get_object(key)
        if found is None:
            return None
        body = found["Body"]

        async def chunks() -> AsyncGenerator[bytes]:
            try:
                while chunk := await asyncio.to_thread(body.read, CHUNK):
                    yield chunk
            finally:
                await asyncio.to_thread(body.close)

        return StoredFile(int(found["ContentLength"]), chunks())

    async def size(self, key: str) -> int | None:
        try:
            head = await asyncio.to_thread(self._s3.head_object, Bucket=self._bucket, Key=key)
        except ClientError as exc:
            if _missing(exc):
                return None
            raise
        return int(head["ContentLength"])

    async def put(self, key: str, body: bytes | IO[bytes]) -> None:
        await asyncio.to_thread(self._s3.put_object, Bucket=self._bucket, Key=key, Body=body)

    async def delete(self, key: str) -> None:
        await asyncio.to_thread(self._s3.delete_object, Bucket=self._bucket, Key=key)

    async def purge(
        self, prefix: str, limit: int, *, before: datetime | None = None
    ) -> tuple[int, bool]:
        gone, after = 0, ""
        # 逐个：对象存储一页最多列 1000 个，往后翻到删够为止
        while True:
            page = await asyncio.to_thread(
                self._s3.list_objects_v2,
                Bucket=self._bucket,
                Prefix=prefix,
                MaxKeys=_DELETE_BATCH,
                StartAfter=after,
            )
            found = page.get("Contents", ())
            keys = [
                {"Key": o["Key"]} for o in found if before is None or o["LastModified"] < before
            ][: limit - gone]
            if keys:
                await asyncio.to_thread(
                    self._s3.delete_objects,
                    Bucket=self._bucket,
                    Delete={"Objects": keys, "Quiet": True},
                )
                gone += len(keys)
            more = bool(page.get("IsTruncated"))
            if not more or gone >= limit:
                return gone, more or gone >= limit
            after = found[-1]["Key"]
