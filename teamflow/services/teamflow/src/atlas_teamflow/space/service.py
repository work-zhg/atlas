from __future__ import annotations

import builtins
import logging
import posixpath
from collections.abc import AsyncIterator
from dataclasses import dataclass
from uuid import UUID

from atlas_base import utcnow
from sqlalchemy.ext.asyncio import AsyncSession

from ..agentplatform import UploadedOut
from ..errors import Conflict, Invalid, NotFound, TFError
from ..i18n import t
from .atlas import AtlasWorkspaces
from .models import FlowSpace, SpaceStatus
from .repository import SpaceRepository

__all__ = ["FlowSpaces", "SpacePath"]

PATH_MAX = 512

logger = logging.getLogger(__name__)


class SpacePath:
    @staticmethod
    def of(raw: str, *, allow_root: bool = False) -> str:
        p = (raw or "").replace("\\", "/").strip().strip("/")
        if not p:
            if allow_root:
                return ""
            raise Invalid("PATH_INVALID", t("space.emptyPath"))
        if len(p) > PATH_MAX:
            raise Invalid("PATH_INVALID", t("space.pathTooLong", count=PATH_MAX))
        parts = p.split("/")
        if any(not s or s.startswith(".") for s in parts):
            raise Invalid("PATH_INVALID", t("space.badPath"))
        return posixpath.normpath(p)


@dataclass(frozen=True)
class SpaceEntry:
    path: str
    name: str
    is_dir: bool
    size: int | None
    modified_at: str | None
    node: str | None


@dataclass(frozen=True)
class SpaceListing:
    dir: str
    entries: list[SpaceEntry]
    truncated: bool


class FlowSpaces:
    def __init__(self, session: AsyncSession, atlas: AtlasWorkspaces) -> None:
        self.session = session
        self.repo = SpaceRepository(session)
        self.atlas = atlas

    async def get(self, space_uuid: UUID) -> FlowSpace:
        s = await self.repo.get(space_uuid)
        if s is None:
            raise NotFound("SPACE_NOT_FOUND", t("space.missing"))
        return s

    async def open(self, *, title: str, actor: UUID) -> FlowSpace:
        space = FlowSpace(title=title[:100], created_by=actor)
        self.repo.add(space)
        await self.session.commit()
        try:
            await self.atlas.open(space.uuid, space.title)
        except TFError:
            space.status, space.released_at, space.release_reason = (
                SpaceStatus.RELEASED,
                utcnow(),
                "failed",
            )
            await self.session.commit()
            raise
        space.status, space.applied_at = SpaceStatus.ACTIVE, utcnow()
        await self.session.flush()
        return space

    async def discard(self, space: FlowSpace) -> None:
        try:
            await self.atlas.release([space.uuid])
        except TFError as exc:
            logger.warning("没用上的流程空间没有释放 space=%s：%s", space.uuid, exc)
            return
        space.status, space.released_at, space.release_reason = (
            SpaceStatus.RELEASED,
            utcnow(),
            "unused",
        )
        await self.session.flush()

    async def bind(self, space_uuid: UUID, process_uuid: UUID) -> None:
        s = await self.get(space_uuid)
        s.process_uuid = process_uuid

    async def seal(self, space_uuid: UUID) -> None:
        s = await self.get(space_uuid)
        if s.status == SpaceStatus.ACTIVE:
            s.status = SpaceStatus.READONLY

    async def release_tenant(self, budget: int) -> int:
        rows = await self.repo.of_tenant(budget)
        await self.atlas.release([s.uuid for s in rows])
        for s in rows:
            s.status, s.released_at, s.release_reason = SpaceStatus.RELEASED, utcnow(), "tenant"
        await self.session.flush()
        return len(rows)

    def _readable(self, s: FlowSpace) -> None:
        if not SpaceStatus(s.status).readable:
            raise Conflict("SPACE_UNAVAILABLE", t("space.released"))

    async def list(self, space_uuid: UUID, dir: str = "") -> SpaceListing:
        s = await self.get(space_uuid)
        self._readable(s)
        d = SpacePath.of(dir, allow_root=True)
        got = await self.atlas.list(s.uuid, d)
        entries: list[SpaceEntry] = []
        for x in got.get("dirs") or []:
            p = str(x.get("path") or "").strip("/")
            entries.append(
                SpaceEntry(
                    p, x.get("name") or p.rsplit("/", 1)[-1], True, None, None, p.split("/", 1)[0]
                )
            )
        for x in got.get("files") or []:
            p = str(x.get("path") or "").strip("/")
            entries.append(
                SpaceEntry(
                    p,
                    x.get("name") or p.rsplit("/", 1)[-1],
                    False,
                    x.get("size"),
                    x.get("modified_at"),
                    p.split("/", 1)[0] if "/" in p else None,
                )
            )
        return SpaceListing(d, entries, bool(got.get("truncated")))

    async def read(self, space_uuid: UUID, path: str) -> tuple[int, AsyncIterator[bytes]]:
        s = await self.get(space_uuid)
        self._readable(s)
        return await self.atlas.read(s.uuid, SpacePath.of(path))

    async def upload(self, space_uuid: UUID, path: str, data: bytes) -> UploadedOut:
        s = await self.get(space_uuid)
        if not s.can_write():
            raise Conflict("SPACE_READONLY", t("space.readOnly"))
        return await self.atlas.write(s.uuid, SpacePath.of(path), data)

    async def exists(self, space_uuid: UUID, paths: builtins.list[str]) -> builtins.list[str]:
        s = await self.get(space_uuid)
        self._readable(s)
        return await self.atlas.missing(s.uuid, [SpacePath.of(p) for p in paths])
