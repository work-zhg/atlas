"""一个人对数据的有效级别 = max(这条数据的授权, 它所属编码的整类授权)。

★ 按「一批」算（一批数据、一批用户、一批编码），查询条数固定；单条是一批里只有一个的特例。
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Sequence
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import DataAcl, DataObject, DataTypeAcl, User
from ..directory.subjects import SubjectResolver
from ..states import Status
from .level import highest

__all__ = ["Hits", "Levels"]


type Hits = list[DataAcl | DataTypeAcl]


class Levels:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.subjects = SubjectResolver(session)

    async def type_hits(
        self, users: Sequence[User], type_uuids: Iterable[UUID]
    ) -> dict[tuple[UUID, UUID], list[DataTypeAcl]]:
        """数据编码级授权 → {(用户, 编码): 命中的授权}。没有的不在结果里。

        ★ 数字员工一律没有（数字员工设计 §3.1）：「全部智能体 · Owner」交给 Agent 等于让 Agent
          管 Agent。授权时已拒绝，这里再兜一次（例如存量数据）。
        """
        able = [u for u in users if u.status != Status.DISABLED and not u.is_digital]
        types = set(type_uuids)
        out: dict[tuple[UUID, UUID], list[DataTypeAcl]] = defaultdict(list)
        if able and types:
            hits = await self.subjects.match(
                DataTypeAcl, able, DataTypeAcl.data_type_uuid.in_(types)
            )
            for uid, rows in hits.items():
                for r in rows:
                    out[(uid, r.data_type_uuid)].append(r)
        return out

    async def of_type(self, user: User, data_type_uuid: UUID) -> tuple[int, list[DataTypeAcl]]:
        """数据编码级：用户对该编码下全部数据的级别。"""
        hits = (await self.type_hits([user], [data_type_uuid])).get((user.uuid, data_type_uuid))
        return highest(hits or ()), hits or []

    async def of_many(
        self, user: User, objects: Sequence[DataObject]
    ) -> dict[UUID, tuple[int, Hits]]:
        """用户对每条数据的有效级别 = max(这条数据的授权, 它所属编码的授权)。"""
        if user.status == Status.DISABLED or not objects:
            return {o.uuid: (0, []) for o in objects}
        ids = [o.uuid for o in objects]
        own: dict[UUID, Hits] = defaultdict(list)
        matched = await self.subjects.match(DataAcl, [user], DataAcl.data_object_uuid.in_(ids))
        for a in matched[user.uuid]:
            own[a.data_object_uuid].append(a)
        by_type = await self.type_hits([user], {o.data_type_uuid for o in objects})
        out: dict[UUID, tuple[int, Hits]] = {}
        for o in objects:
            hits: Hits = [*own.get(o.uuid, ()), *by_type.get((user.uuid, o.data_type_uuid), ())]
            out[o.uuid] = (highest(hits), hits)
        return out

    async def of(self, user: User, obj: DataObject) -> tuple[int, Hits]:
        return (await self.of_many(user, [obj]))[obj.uuid]
