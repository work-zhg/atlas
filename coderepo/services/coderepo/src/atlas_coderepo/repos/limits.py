from __future__ import annotations

import hashlib
from collections.abc import AsyncIterator
from dataclasses import dataclass

from ..errors import Conflict, Invalid
from ..i18n import t
from ..instances import HostFactory, Instance

__all__ = ["RepoLimits", "exactly"]

GB = 1024**3


@dataclass(frozen=True)
class RepoLimits:
    max_files: int
    max_commit_bytes: int
    max_large_bytes: int
    max_total_bytes: int

    def commit(self, size: int) -> None:
        if size > self.max_commit_bytes:
            raise Invalid(
                "COMMIT_TOO_LARGE",
                t("repo.commitTooLarge", size=size, most=self.max_commit_bytes),
            )

    def large(self, size: int) -> None:
        if size > self.max_large_bytes:
            raise Invalid(
                "FILE_TOO_LARGE", t("repo.fileTooLarge", size=size, most=self.max_large_bytes)
            )

    async def room(self, factory: HostFactory, instance: Instance, adding: int) -> None:
        if not adding or not self.max_total_bytes or not instance.provided or not instance.org:
            return
        used = await (await factory.platform(instance)).used_bytes(instance.org)
        if used + adding > self.max_total_bytes:
            raise Conflict(
                "NO_ROOM",
                t(
                    "repo.quotaExceeded",
                    most=f"{self.max_total_bytes / GB:g}",
                    used=f"{used / GB:.1f}",
                ),
            )


async def exactly(sha256: str, size: int, chunks: AsyncIterator[bytes]) -> AsyncIterator[bytes]:
    seen, digest = 0, hashlib.sha256()
    held = b""
    async for chunk in chunks:
        seen += len(chunk)
        if seen > size:
            break
        digest.update(chunk)
        if held:
            yield held
        held = chunk
    if seen != size or digest.hexdigest() != sha256:
        raise Invalid("LARGE_FILE_BROKEN", t("repo.uploadMismatch"))
    if held:
        yield held
