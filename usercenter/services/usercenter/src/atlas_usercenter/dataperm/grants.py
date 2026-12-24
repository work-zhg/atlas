"""改数据授权（权限设计 §10、§11，c4-model/usercenter/code-dataperm.html DataGrants）。

★ 管理台和开放接口走同一份：是谁在改写在 GrantAuthority 里。只有对该数据有效级别为 Owner 的人能改；
  应用以自身身份只能「写入首个 Owner」和「清理整条数据」，其他修改必须带 operator 且其为 Owner
  —— 应用无法绕过 Owner 规则（owner_rule.py）。
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, TypedDict
from uuid import UUID

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..common import GrantedOut
from ..db.models import App, DataAcl, DataObject, DataType, User
from ..errors import Forbidden, Invalid, NotFound
from ..kernel.audit import Actor, record
from ..states import AclSource, SubjectType
from .authority import GrantAuthority
from .level import Level
from .objects import DataObjects
from .owner_rule import OwnerRule
from .subjects import Subject, check_subjects, on_subjects

__all__ = ["DataGrants", "ObjectGrants"]


@dataclass(frozen=True)
class ObjectGrants:
    """开放接口一次写入里的一条数据：标识、名字、要写的授权 (级别, 对象, 含下级)。"""

    data_id: str
    data_name: str | None
    grants: list[tuple[Any, Subject, bool]]


class GrantWrittenOut(TypedDict):
    data_object_id: str
    data_object_created: bool
    added: int
    updated: int


class DataWrittenOut(TypedDict):
    data_id: str
    data_object_id: str
    created: bool


class GrantsWrittenOut(TypedDict):
    added: int
    updated: int
    items: list[DataWrittenOut]


class DataGrants:
    def __init__(self, session: AsyncSession, actor: Actor) -> None:
        self.session = session
        self.actor = actor
        self.objects = DataObjects(session)
        self.owners = OwnerRule(session)

    @staticmethod
    def _person(by: GrantAuthority) -> User:
        if by.person is None:
            raise Forbidden("OWNER_REQUIRED", "数据已有授权，修改须带 operator 且其为 Owner")
        return by.person

    @staticmethod
    def _app(by: GrantAuthority) -> App:
        if by.app is None:
            raise ValueError("登记数据只有应用能做")
        return by.app

    # ───────────────────────────── 写入

    async def add(
        self,
        by: GrantAuthority,
        obj_uuid: UUID,
        level: Any,
        subjects: Sequence[Subject],
        include_sub: bool,
    ) -> GrantedOut:
        obj = await self.owners.lock_one(obj_uuid)
        await self.owners.check(self._person(by), obj)
        lv = Level.parse(level)
        names = await check_subjects(self.session, subjects)
        added, updated = await self._upsert(
            {obj.uuid: [(lv, s, include_sub) for s in subjects]}, source=AclSource.MANUAL
        )
        await self.owners.assert_owned(obj.uuid)
        record(
            self.session,
            self.actor,
            "data_acl.add",
            "data",
            obj.uuid,
            await self.objects.label(obj),
            level=lv.label,
            subjects=names,
        )
        return {"added": added, "updated": updated}

    async def write_one(
        self,
        by: GrantAuthority,
        *,
        data_code: str,
        data_id: str,
        data_name: str | None,
        grants: list[tuple[Any, Subject, bool]],
    ) -> GrantWrittenOut:
        """给一条数据写入一条或多条授权（write 的特例）。"""
        res = await self.write(
            by,
            data_code=data_code,
            objects=[ObjectGrants(data_id, data_name, grants)],
        )
        one = res["items"][0]
        return {
            "data_object_id": one["data_object_id"],
            "data_object_created": one["created"],
            "added": res["added"],
            "updated": res["updated"],
        }

    async def write(
        self, by: GrantAuthority, *, data_code: str, objects: Sequence[ObjectGrants]
    ) -> GrantsWrittenOut:
        """给一条或多条数据写入授权，在一个事务里：有一条不合规就都不写。

        ★ 数据还没有任何授权时（创建场景），应用可以不带 operator 一次写入多条，
          但其中至少一条是 OWNER；
          已有授权时必须带 operator，且其为 Owner 或数据管理员 —— 应用无法绕过 Owner 规则。
        """
        app, operator = self._app(by), by.person
        if not objects or any(not o.grants for o in objects):
            raise Invalid("VALIDATION_FAILED", "至少给出一条授权")
        dt = await self.objects.type_of(app, data_code)
        want: dict[str, ObjectGrants] = {}
        for o in objects:
            data_id = (o.data_id or "").strip()
            if not data_id or len(data_id) > 64:
                raise Invalid("VALIDATION_FAILED", "data_id 必填，最长 64 字符")
            if data_id in want:
                raise Invalid("VALIDATION_FAILED", f"data_id 重复：{data_id}")
            want[data_id] = o
        parsed = {
            i: [(Level.parse(p), subj, sub) for p, subj, sub in o.grants] for i, o in want.items()
        }
        await check_subjects(
            self.session, [subj for rows in parsed.values() for _, subj, _ in rows]
        )
        found = await self.objects.many(dt, want)
        created = {
            i: DataObject(
                data_type_uuid=dt.uuid,
                data_id=i,
                data_name=(o.data_name or "").strip()[:100] or None,
            )
            for i, o in want.items()
            if i not in found
        }
        self.session.add_all(created.values())
        await self.session.flush()
        found |= created
        await self.owners.lock(o.uuid for o in found.values())
        granted = set(
            await self.session.scalars(
                select(DataAcl.data_object_uuid)
                .where(DataAcl.data_object_uuid.in_([o.uuid for o in found.values()]))
                .distinct()
            )
        )
        if granted:
            if operator is None:
                raise Forbidden("OWNER_REQUIRED", "数据已有授权，修改须带 operator 且其为 Owner")
            await self.owners.check(
                operator, *(o for o in found.values() if o.uuid in granted), code="OWNER_REQUIRED"
            )
        for i, rows in parsed.items():
            obj = found[i]
            if obj.uuid not in granted and not any(lv == Level.OWNER for lv, _, _ in rows):
                raise Invalid("OWNER_REQUIRED", "数据的第一次授权中必须至少有一条 OWNER")
            name = (want[i].data_name or "").strip()[:100]
            if name and not obj.data_name:
                obj.data_name = name
        added, updated = await self._upsert(
            {found[i].uuid: rows for i, rows in parsed.items()},
            source=AclSource.API,
            app_uuid=app.uuid,
        )
        await self.owners.assert_owned(*(o.uuid for o in found.values()))
        labels = await self.objects.labels(found.values())
        for i, rows in parsed.items():
            record(
                self.session,
                Actor.app(app.uuid),
                "data_acl.api_write",
                "data",
                found[i].uuid,
                labels[found[i].uuid],
                grants=[lv.label for lv, _, _ in rows],
                operator=operator.account if operator else None,
            )
        return {
            "added": added,
            "updated": updated,
            "items": [
                {"data_id": i, "data_object_id": str(found[i].uuid), "created": i in created}
                for i in want
            ],
        }

    async def _upsert(
        self,
        grants: Mapping[UUID, Sequence[tuple[int, Subject, bool]]],
        *,
        source: str,
        app_uuid: UUID | None = None,
    ) -> tuple[int, int]:
        """写授权：{数据: [(级别, 对象, 含下级)]}。对象在这条数据上已有授权就改，没有就加。

        调用方已经锁住这些数据（_lock），查和写之间不会有别人插进来。
        """
        existing = {
            (a.data_object_uuid, a.user_uuid or a.dept_uuid): a
            for a in await self.session.scalars(
                select(DataAcl).where(
                    DataAcl.data_object_uuid.in_(list(grants)),
                    on_subjects(DataAcl, [s for gs in grants.values() for _, s, _ in gs]),
                )
            )
        }
        added = updated = 0
        for obj_uuid, rows in grants.items():
            for level, (st, sid), sub in rows:
                include_sub = sub if st == "dept" else False
                acl = existing.get((obj_uuid, sid))
                if acl is not None:
                    acl.level = level
                    acl.include_sub = include_sub
                    acl.source = source
                    acl.granted_by = self.actor.user_uuid
                    acl.granted_app_uuid = app_uuid
                    updated += 1
                    continue
                acl = existing[(obj_uuid, sid)] = DataAcl(
                    data_object_uuid=obj_uuid,
                    level=level,
                    subject_type=st,
                    user_uuid=sid if st == "user" else None,
                    dept_uuid=sid if st == "dept" else None,
                    include_sub=include_sub,
                    source=source,
                    granted_by=self.actor.user_uuid,
                    granted_app_uuid=app_uuid,
                )
                self.session.add(acl)
                added += 1
        return added, updated

    # ───────────────────────────── 修改、收回

    async def _acls(self, by: GrantAuthority, acl_uuids: Iterable[UUID]) -> list[DataAcl]:
        """要改的这些授权。查不到的（已经收回了）不在结果里；应用只能碰自己数据编码上的。"""
        ids = set(acl_uuids)
        if by.app is None:
            return list(await self.session.scalars(select(DataAcl).where(DataAcl.uuid.in_(ids))))
        rows = (
            await self.session.execute(
                select(DataAcl, DataType.app_uuid)
                .join(DataObject, DataObject.uuid == DataAcl.data_object_uuid)
                .join(DataType, DataType.uuid == DataObject.data_type_uuid)
                .where(DataAcl.uuid.in_(ids))
            )
        ).tuples()
        out = []
        for acl, app_uuid in rows:
            if app_uuid != by.app.uuid:
                raise Forbidden("DATA_TYPE_NOT_OWNED", "数据编码不属于调用方应用")
            out.append(acl)
        return out

    async def _acl(self, by: GrantAuthority, acl_uuid: UUID) -> DataAcl:
        rows = await self._acls(by, [acl_uuid])
        if not rows:
            raise NotFound("DATA_ACL_NOT_FOUND", "数据授权不存在")
        return rows[0]

    async def change(
        self,
        by: GrantAuthority,
        acl_uuid: UUID,
        *,
        level: Any = None,
        include_sub: bool | None = None,
    ) -> None:
        me = self._person(by)
        a = await self._acl(by, acl_uuid)
        obj = await self.owners.lock_one(a.data_object_uuid)
        await self.owners.check(me, obj)
        changes: dict[str, Any] = {}
        if level is not None:
            lv = Level.parse(level)
            if lv != a.level:
                changes["level"] = [Level(a.level).label, lv.label]
                a.level = lv
        if (
            include_sub is not None
            and a.subject_type == SubjectType.DEPT
            and include_sub != a.include_sub
        ):
            changes["include_sub"] = include_sub
            a.include_sub = include_sub
        a.source = AclSource.MANUAL
        a.granted_by = me.uuid
        await self.owners.assert_owned(obj.uuid)
        if changes:
            record(
                self.session,
                self.actor,
                "data_acl.update",
                "data",
                obj.uuid,
                await self.objects.label(obj),
                changes=changes,
            )

    async def revoke(self, by: GrantAuthority, acl_uuid: UUID) -> None:
        await self._revoke(by, [await self._acl(by, acl_uuid)])

    async def revoke_many(self, by: GrantAuthority, acl_uuids: Sequence[UUID]) -> dict[str, int]:
        """收回一批授权。已经不在的跳过（重试不报错）。"""
        rows = await self._acls(by, acl_uuids)
        await self._revoke(by, rows)
        return {"revoked": len(rows)}

    async def _revoke(self, by: GrantAuthority, rows: Sequence[DataAcl]) -> None:
        """收回一批授权（可以落在不同的数据上）：操作人要是每条数据的 Owner，收完都还有 Owner。"""
        if not rows:
            return
        objects = await self.owners.lock({a.data_object_uuid for a in rows})
        await self.owners.check(self._person(by), *objects.values())
        await self.session.execute(delete(DataAcl).where(DataAcl.uuid.in_([a.uuid for a in rows])))
        await self.owners.assert_owned(*objects)
        for uuid, label in (await self.objects.labels(objects.values())).items():
            record(
                self.session,
                self.actor,
                "data_acl.delete",
                "data",
                uuid,
                label,
                count=sum(1 for a in rows if a.data_object_uuid == uuid),
            )

    # ───────────────────────────── 应用维护自己的数据

    async def rename(self, app: App, *, data_code: str, data_id: str, data_name: str) -> None:
        obj = await self.objects.require(app, data_code, data_id)
        name = (data_name or "").strip()[:100]
        if not name:
            raise Invalid("VALIDATION_FAILED", "data_name 不能为空")
        if name != obj.data_name:
            old, obj.data_name = obj.data_name, name
            record(
                self.session, Actor.app(app.uuid), "data.rename", "data", obj.uuid, name, old=old
            )
            await self.session.flush()

    async def remove(self, app: App, *, data_code: str, data_ids: Sequence[str]) -> dict[str, int]:
        """应用里的数据删了：清掉这些数据和它们的全部授权。没登记过的跳过。"""
        dt = await self.objects.type_of(app, data_code)
        objects = list((await self.objects.many(dt, data_ids)).values())
        if not objects:
            return {"deleted_acls": 0}
        ids = [o.uuid for o in objects]
        counts = dict(
            (
                await self.session.execute(
                    select(DataAcl.data_object_uuid, func.count())
                    .where(DataAcl.data_object_uuid.in_(ids))
                    .group_by(DataAcl.data_object_uuid)
                )
            )
            .tuples()
            .all()
        )
        labels = await self.objects.labels(objects)
        # 授权由外键 ON DELETE CASCADE 一并清理
        await self.session.execute(delete(DataObject).where(DataObject.uuid.in_(ids)))
        for uuid in ids:
            record(
                self.session,
                Actor.app(app.uuid),
                "data.cleanup",
                "data",
                uuid,
                labels[uuid],
                deleted_acls=counts.get(uuid, 0),
            )
        return {"deleted_acls": sum(counts.values())}
