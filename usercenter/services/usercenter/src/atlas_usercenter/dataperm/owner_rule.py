from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import DataAcl, DataObject, User
from ..directory.subjects import SubjectResolver
from ..errors import Conflict, Forbidden, NotFound
from ..i18n import t
from ..states import Status
from .level import Level
from .levels import Levels

__all__ = ["OwnerRule"]


class OwnerRule:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.levels = Levels(session)
        self.subjects = SubjectResolver(session)

    async def lock(self, obj_uuids: Iterable[UUID]) -> dict[UUID, DataObject]:
        ids = set(obj_uuids)
        rows = await self.session.scalars(
            select(DataObject)
            .where(DataObject.uuid.in_(ids))
            .order_by(DataObject.id)
            .with_for_update()
        )
        found = {o.uuid: o for o in rows}
        if len(found) != len(ids):
            raise NotFound("DATA_NOT_FOUND", t("data.notFound"))
        return found

    async def lock_one(self, obj_uuid: UUID) -> DataObject:
        return (await self.lock([obj_uuid]))[obj_uuid]

    async def check(self, user: User, *objects: DataObject, code: str = "NOT_DATA_OWNER") -> None:
        levels = await self.levels.of_many(user, objects)
        if any(level < Level.OWNER for level, _ in levels.values()):
            raise Forbidden(code, t("dataGrant.ownerOnly"))

    async def assert_owned(self, *obj_uuids: UUID) -> None:
        await self.session.flush()
        if await self.missing(obj_uuids):
            raise Conflict("LAST_DATA_OWNER", t("dataGrant.keepOwner"))

    async def missing(self, obj_uuids: Iterable[UUID]) -> set[UUID]:
        ids = set(obj_uuids)
        owners = list(
            await self.session.scalars(
                select(DataAcl).where(
                    DataAcl.data_object_uuid.in_(ids), DataAcl.level == Level.OWNER
                )
            )
        )
        users = await self.subjects.expand(owners)
        if users:
            active = await self.session.scalars(
                select(User.uuid).where(User.uuid.in_(list(users)), User.status == Status.ACTIVE)
            )
            ids -= {a.data_object_uuid for uid in active for a in users[uid]}
        return ids

    async def names(self, acl: Iterable[DataAcl]) -> dict[UUID, list[str]]:
        owners = await self.subjects.expand([a for a in acl if a.level == Level.OWNER])
        out: dict[UUID, list[str]] = defaultdict(list)
        if owners:
            rows = await self.session.execute(
                select(User.uuid, User.name)
                .where(User.uuid.in_(list(owners)), User.status == Status.ACTIVE)
                .order_by(User.id)
            )
            for uid, name in rows:
                for obj_uuid in dict.fromkeys(a.data_object_uuid for a in owners[uid]):
                    out[obj_uuid].append(name)
        return out
