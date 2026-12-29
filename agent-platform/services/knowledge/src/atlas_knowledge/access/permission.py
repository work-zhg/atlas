from __future__ import annotations

from collections.abc import Collection, Sequence
from uuid import UUID

from atlas_ucclient import Level
from sqlalchemy import ColumnElement, or_, select, true
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import Dataset
from ..errors import Forbidden, NotFound
from ..i18n import t
from .auth import Principal
from .perms import DataPermissions

__all__ = ["AccessControl", "DatasetAccess", "Visibility"]


def _with_public(ds: Dataset, level: Level) -> Level:
    return max(level, Level.READ) if ds.visibility == "public" else level


class Visibility:
    def __init__(self, p: Principal, levels: dict[str, Level], type_level: Level) -> None:
        self.p = p
        self._levels = levels
        self.type_level = type_level

    @property
    def clause(self) -> ColumnElement[bool]:
        if self.type_level >= Level.READ:
            return true()
        readable = [UUID(i) for i in self._levels]
        public = Dataset.visibility == "public"
        return or_(public, Dataset.uuid.in_(readable)) if readable else public

    def level(self, ds: Dataset) -> Level:
        return _with_public(ds, max(self._levels.get(str(ds.uuid), Level.NONE), self.type_level))


class DatasetAccess:
    def __init__(self, ds: Dataset, p: Principal, level: Level) -> None:
        self.ds = ds
        self.p = p
        self.level = level

    @property
    def is_admin(self) -> bool:
        return self.level == Level.OWNER

    @property
    def can_read(self) -> bool:
        return self.level >= Level.READ

    @property
    def can_write(self) -> bool:
        return self.level >= Level.WRITE

    def require_write(self) -> None:
        if not self.can_write:
            raise Forbidden(t("access.cannotEdit"))

    def require_admin(self) -> None:
        if not self.is_admin:
            raise Forbidden(t("access.ownerOnly"))


class AccessControl:
    def __init__(self, perms: DataPermissions) -> None:
        self._perms = perms

    async def visible(self, p: Principal) -> Visibility:
        levels, type_level = await self._perms.accessible(p.auth_uid, "READ")
        return Visibility(p, {i: Level.of(v) for i, v in levels.items()}, Level.of(type_level))

    async def accesses(
        self, session: AsyncSession, dataset_uuids: Collection[UUID], p: Principal
    ) -> dict[UUID, DatasetAccess]:
        rows = (await session.scalars(select(Dataset).where(Dataset.uuid.in_(dataset_uuids)))).all()
        levels = await self._perms.levels(p.auth_uid, [str(d.uuid) for d in rows])
        return {
            d.uuid: DatasetAccess(d, p, _with_public(d, Level.of(levels[str(d.uuid)])))
            for d in rows
        }

    async def datasets(
        self, session: AsyncSession, dataset_uuids: Sequence[UUID], p: Principal
    ) -> list[DatasetAccess]:
        found = await self.accesses(session, dataset_uuids, p)
        out = [a for u in dict.fromkeys(dataset_uuids) if (a := found.get(u)) and a.can_read]
        if len(out) != len(set(dataset_uuids)):
            raise NotFound(t("base.missing"))
        return out

    async def dataset(
        self, session: AsyncSession, dataset_uuid: UUID, p: Principal
    ) -> DatasetAccess:
        return (await self.datasets(session, [dataset_uuid], p))[0]

    async def readable(
        self,
        subject: str | None,
        dataset_ids: list[UUID],
        public: set[UUID] | frozenset[UUID] = frozenset(),
    ) -> set[UUID]:
        if not subject or not dataset_ids:
            return set()
        ok = {d for d in dataset_ids if d in public}
        private = [d for d in dataset_ids if d not in public]
        levels = await self._perms.levels(subject, [str(d) for d in private])
        return ok | {d for d in private if Level.of(levels[str(d)]) >= Level.READ}
