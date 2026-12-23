"""Owner 规则：只有 Owner 能改授权；改完至少还有一名未停用的 Owner。

★ 先锁数据再检查，写完再查一遍还有没有 Owner（assert_owned）：能弄丢 Owner 的写法很多，
  逐条预判容易漏。
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import DataAcl, DataObject, User
from ..directory.subjects import SubjectResolver
from ..errors import Conflict, Forbidden, NotFound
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
        """锁住这些数据再做 Owner 校验，避免两名 Owner 同时互相移除。按 id 顺序锁，不会互相等。"""
        ids = set(obj_uuids)
        rows = await self.session.scalars(
            select(DataObject)
            .where(DataObject.uuid.in_(ids))
            .order_by(DataObject.id)
            .with_for_update()
        )
        found = {o.uuid: o for o in rows}
        if len(found) != len(ids):
            raise NotFound("DATA_NOT_FOUND", "数据不存在")
        return found

    async def lock_one(self, obj_uuid: UUID) -> DataObject:
        return (await self.lock([obj_uuid]))[obj_uuid]

    async def check(self, user: User, *objects: DataObject, code: str = "NOT_DATA_OWNER") -> None:
        """修改授权：对每条数据的有效级别都为 Owner（含该编码的编码级 Owner）。"""
        levels = await self.levels.of_many(user, objects)
        if any(level < Level.OWNER for level, _ in levels.values()):
            raise Forbidden(code, "只有 Owner 可以修改这条数据的授权")

    async def assert_owned(self, *obj_uuids: UUID) -> None:
        await self.session.flush()
        if await self.missing(obj_uuids):
            raise Conflict("LAST_DATA_OWNER", "至少保留一名可用的 Owner")

    async def missing(self, obj_uuids: Iterable[UUID]) -> set[UUID]:
        """这些数据里，哪些已经没有未停用的 Owner。"""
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
        """{数据: 未停用的 Owner 的名字}。"""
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
