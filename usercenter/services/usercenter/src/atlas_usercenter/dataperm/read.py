"""查数据权限（权限设计 §10、§11，c4-model/usercenter/code-dataperm.html DataPermissions）。

两个粒度，同属数据权限（不经角色 / 操作码）：
  数据授权       uc_data_acl       对某一条数据
  数据编码级授权 uc_data_type_acl  对某编码下的全部数据（如「全部智能体 · Owner」）
对某条数据的有效级别 = max(两者)。编码级授权不计入「至少保留一名 Owner」，也不进持有人列表 ——
它是对全部数据的兜底管理，不是某条数据的成员。

★ 判权、读授权都按「一批」写，查询条数固定。业务系统不许循环调单条接口，用 /batch 那几个。
"""

from __future__ import annotations

import builtins
from collections import defaultdict
from collections.abc import Sequence
from typing import Any, NotRequired, TypedDict
from uuid import UUID

from atlas_base import iso
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..common import Page
from ..db.models import App, DataAcl, DataObject, DataType, DataTypeAcl, Dept, User
from ..directory.subjects import SubjectResolver
from ..errors import Forbidden, Invalid, NotFound
from ..states import AclSource, Status, SubjectType
from .level import GrantLevel, Level, LevelName, grant_level, highest, level_name
from .levels import Levels
from .objects import DataObjects
from .owner_rule import OwnerRule
from .views import AclOut, GrantSourceOut, acl_views, dept_names, describe, sources

__all__ = ["DataPermissions"]


class DataRowOut(TypedDict):
    """数据权限页的一行。"""

    id: str
    data_code: str
    data_type_name: str
    app: str | None
    data_id: str
    data_name: str | None
    my_level: LevelName
    #: 所有者的名字
    owners: list[str]
    user_grants: int
    dept_grants: int
    created_at: str


class DataGrantSubject(TypedDict):
    type: SubjectType
    id: str
    name: str
    #: 下面两项只有人才有
    account: NotRequired[str]
    status: NotRequired[Status]


class DataGrantOut(TypedDict):
    """数据详情里的一条授权：比开放接口多了谁授的。"""

    id: str
    level: GrantLevel
    subject: DataGrantSubject
    include_sub: bool
    source: AclSource
    granted_by: str | None
    #: 业务系统写的授权：是哪个应用
    granted_app: str | None
    granted_at: str


class LevelOut(TypedDict):
    """有效级别和它从哪来。"""

    permission: LevelName
    sources: list[GrantSourceOut]


class AccessibleRow(TypedDict):
    data_id: str
    permission: GrantLevel


class AccessiblePageOut(TypedDict):
    total: int
    items: list[AccessibleRow]
    #: 对这个编码下全部数据的级别
    type_permission: LevelName


class HolderUser(TypedDict):
    id: str
    account: str
    name: str


class HolderOut(TypedDict):
    """实际有权限的一个人（部门授权已经展开到人）。"""

    user: HolderUser
    permission: GrantLevel
    sources: list[GrantSourceOut]


class AccessibleDataOut(TypedDict):
    """一个人在一个编码下能访问什么。"""

    #: 授给单条数据的：{数据 id: 级别}
    items: dict[str, GrantLevel]
    #: 对这个编码下全部数据的级别
    type_permission: LevelName


class DataCounts(TypedDict):
    """数据权限页几个页签后面的数字。"""

    #: 我是 Owner 的
    mine: int
    #: 共享给我的（只读、读写）
    access: int
    #: 全部：能看全部数据的人才有
    all: NotRequired[int]


class DataPageOut(TypedDict):
    total: int
    items: list[DataRowOut]
    counts: DataCounts


class UserDataRow(TypedDict):
    id: str
    data_code: str
    data_name: str
    level: GrantLevel


class UserDataType(TypedDict):
    data_code: str
    name: str
    level: GrantLevel


class UserDataOut(TypedDict):
    total: int
    items: list[UserDataRow]
    types: list[UserDataType]


class DataHolderUser(TypedDict):
    id: str
    name: str
    account: str


class DataHolderOut(TypedDict):
    user: DataHolderUser
    dept: str
    level: GrantLevel
    sources: list[GrantSourceOut]


class DataHolderPageOut(TypedDict):
    items: list[DataHolderOut]
    total: int


class DataDetailOut(TypedDict):
    id: str
    data_code: str
    data_type_name: str
    app: str
    data_id: str
    data_name: str | None
    created_at: str
    my_level: LevelName
    my_sources: list[GrantSourceOut]
    is_owner: bool
    can_manage: bool
    acl: list[DataGrantOut]
    has_active_owner: bool


class DataPermissions:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.subjects = SubjectResolver(session)
        self.levels = Levels(session)
        self.objects = DataObjects(session)
        self.owners = OwnerRule(session)

    async def dept_grants(self, dept_uuid: UUID) -> int:
        """直接授给这个部门的数据授权有几条：删部门的影响面。"""
        return int(
            await self.session.scalar(
                select(func.count()).select_from(DataAcl).where(DataAcl.dept_uuid == dept_uuid)
            )
            or 0
        )

    # ───────────────────────────── 管理台

    async def list(
        self,
        me: User,
        *,
        scope: str,
        data_code: str | None,
        q: str | None,
        page: Page,
        can_view_all: bool,
    ) -> DataPageOut:
        # ★ 管理台会话只属于未停用用户（access/ 已拒绝停用账号），这里无需再判停用
        lvl = (
            select(DataAcl.data_object_uuid.label("obj"), func.max(DataAcl.level).label("level"))
            .where(await self.subjects.filter(DataAcl, me))
            .group_by(DataAcl.data_object_uuid)
            .subquery()
        )
        stmt = (
            select(DataObject, DataType, lvl.c.level)
            .join(DataType, DataType.uuid == DataObject.data_type_uuid)
            .outerjoin(lvl, lvl.c.obj == DataObject.uuid)
        )
        if scope == "mine":
            stmt = stmt.where(lvl.c.level == Level.OWNER)
        elif scope == "access":
            stmt = stmt.where(lvl.c.level.in_([Level.READ, Level.WRITE]))
        elif scope == "all":
            if not can_view_all:
                raise Forbidden("PERMISSION_DENIED", "缺少操作权限：data:view")
        else:
            raise Invalid("VALIDATION_FAILED", "scope 只能是 mine / access / all")
        if data_code:
            stmt = stmt.where(DataType.code == data_code)
        if q:
            like = f"%{q.strip()}%"
            stmt = stmt.where(or_(DataObject.data_name.like(like), DataObject.data_id.like(like)))
        total = await self.session.scalar(select(func.count()).select_from(stmt.subquery()))
        rows = (
            await self.session.execute(
                stmt.order_by(DataObject.created_at.desc()).offset(page.offset).limit(page.limit)
            )
        ).all()
        apps = {a.uuid: a.name for a in await self.session.scalars(select(App))}
        acl_of: dict[UUID, list[DataAcl]] = defaultdict(list)
        for a in await self.session.scalars(
            select(DataAcl).where(DataAcl.data_object_uuid.in_([obj.uuid for obj, _, _ in rows]))
        ):
            acl_of[a.data_object_uuid].append(a)
        owners = await self.owners.names([a for rs in acl_of.values() for a in rs])
        items: list[DataRowOut] = []
        for obj, dt, level in rows:
            acl = acl_of.get(obj.uuid, [])
            items.append(
                {
                    "id": str(obj.uuid),
                    "data_code": dt.code,
                    "data_type_name": dt.name,
                    "app": apps.get(dt.app_uuid),
                    "data_id": obj.data_id,
                    "data_name": obj.data_name,
                    "my_level": level_name(level),
                    "owners": owners.get(obj.uuid, []),
                    "user_grants": sum(1 for a in acl if a.subject_type == SubjectType.USER),
                    "dept_grants": sum(1 for a in acl if a.subject_type == SubjectType.DEPT),
                    "created_at": iso(obj.created_at),
                }
            )
        counts: DataCounts = {
            "mine": int(
                await self.session.scalar(
                    select(func.count()).select_from(lvl).where(lvl.c.level == Level.OWNER)
                )
                or 0
            ),
            "access": int(
                await self.session.scalar(
                    select(func.count())
                    .select_from(lvl)
                    .where(lvl.c.level.in_([Level.READ, Level.WRITE]))
                )
                or 0
            ),
        }
        if can_view_all:
            counts["all"] = int(
                await self.session.scalar(select(func.count()).select_from(DataObject)) or 0
            )
        return {"total": total or 0, "items": items, "counts": counts}

    async def of_user(self, user: User, page: Page) -> UserDataOut:
        """这个人能访问的数据（授给单条数据的，和整类授权），用户详情「权限」分页用。

        整类授权单独给出（types），不把「全部」展开成一条条数据。
        """
        if user.status == Status.DISABLED:
            return {"total": 0, "items": [], "types": []}
        lvl = (
            select(DataAcl.data_object_uuid.label("obj"), func.max(DataAcl.level).label("level"))
            .where(await self.subjects.filter(DataAcl, user))
            .group_by(DataAcl.data_object_uuid)
            .subquery()
        )
        stmt = (
            select(DataObject, DataType, lvl.c.level)
            .join(lvl, lvl.c.obj == DataObject.uuid)
            .join(DataType, DataType.uuid == DataObject.data_type_uuid)
        )
        total = await self.session.scalar(select(func.count()).select_from(lvl))
        rows = (
            await self.session.execute(
                stmt.order_by(DataObject.id).offset(page.offset).limit(page.limit)
            )
        ).all()
        type_hits = await self.subjects.match(DataTypeAcl, [user])
        best: dict[UUID, int] = {}
        for a in [] if user.is_digital else type_hits[user.uuid]:
            best[a.data_type_uuid] = max(a.level, best.get(a.data_type_uuid, 0))
        types = (
            list(await self.session.scalars(select(DataType).where(DataType.uuid.in_(list(best)))))
            if best
            else []
        )
        return {
            "total": total or 0,
            "items": [
                {
                    "id": str(obj.uuid),
                    "data_code": dt.code,
                    "data_name": obj.data_name or obj.data_id,
                    # 整类授权更高的按整类算
                    "level": grant_level(max(level, best.get(dt.uuid, 0))),
                }
                for obj, dt, level in rows
            ],
            "types": [
                {"data_code": t.code, "name": t.name, "level": grant_level(best[t.uuid])}
                for t in types
            ],
        }

    async def _visible(
        self, me: User, obj_uuid: UUID, *, can_view_all: bool
    ) -> tuple[DataObject, int, builtins.list[Any]]:
        """这条数据、我的级别、级别从哪来；看不到的抛 403。"""
        obj = (
            await self.session.execute(select(DataObject).where(DataObject.uuid == obj_uuid))
        ).scalar_one_or_none()
        if obj is None:
            raise NotFound("DATA_NOT_FOUND", "数据不存在")
        level, hits = await self.levels.of(me, obj)
        if level == 0 and not can_view_all:
            raise Forbidden("PERMISSION_DENIED", "没有这条数据的权限")
        return obj, level, hits

    async def holders(
        self, me: User, obj_uuid: UUID, *, can_view_all: bool, page: Page
    ) -> DataHolderPageOut:
        """实际能访问的人（停用的不算），级别高的在前。授给一个大部门时就是整个部门，所以分页。"""
        obj, _, _ = await self._visible(me, obj_uuid, can_view_all=can_view_all)
        acl = list(
            await self.session.scalars(select(DataAcl).where(DataAcl.data_object_uuid == obj.uuid))
        )
        granted = await self.subjects.expand(acl)
        if not granted:
            return {"items": [], "total": 0}
        # 级别是算出来的，库里排不了序：只取账号来排，一页的人再取详情
        accounts = await self.session.execute(
            select(User.uuid, User.account).where(
                User.uuid.in_(list(granted)), User.status != Status.DISABLED
            )
        )
        ordered = sorted(accounts, key=lambda r: (-highest(granted[r.uuid]), r.account))
        shown = [r.uuid for r in ordered[page.offset : page.offset + page.limit]]
        users = {
            u.uuid: u for u in await self.session.scalars(select(User).where(User.uuid.in_(shown)))
        }
        depts = {d.uuid: d.name for d in await self.session.scalars(select(Dept))}
        return {
            "items": [
                {
                    "user": {
                        "id": str(uid),
                        "name": users[uid].name,
                        "account": users[uid].account,
                    },
                    "dept": depts[d] if (d := users[uid].dept_uuid) else "数字员工",
                    "level": grant_level(highest(granted[uid])),
                    "sources": describe(granted[uid], depts),
                }
                for uid in shown
            ],
            "total": len(ordered),
        }

    async def detail(self, me: User, obj_uuid: UUID, *, can_view_all: bool) -> DataDetailOut:
        obj, level, hits = await self._visible(me, obj_uuid, can_view_all=can_view_all)
        dt = (
            await self.session.execute(select(DataType).where(DataType.uuid == obj.data_type_uuid))
        ).scalar_one()
        app = (await self.session.execute(select(App).where(App.uuid == dt.app_uuid))).scalar_one()
        acl = list(
            await self.session.scalars(
                select(DataAcl)
                .where(DataAcl.data_object_uuid == obj.uuid)
                .order_by(DataAcl.level.desc(), DataAcl.id)
            )
        )
        users = {
            u.uuid: u
            for u in await self.session.scalars(
                select(User).where(
                    User.uuid.in_(
                        {a.user_uuid for a in acl if a.user_uuid}
                        | {a.granted_by for a in acl if a.granted_by}
                    )
                )
            )
        }
        depts = {d.uuid: d for d in await self.session.scalars(select(Dept))}
        acl_out: list[DataGrantOut] = []
        for a in acl:
            subject: DataGrantSubject
            if a.subject_type == SubjectType.USER:
                u = users[a.user_uuid]  # type: ignore[index]
                subject = {
                    "type": SubjectType.USER,
                    "id": str(u.uuid),
                    "name": u.name,
                    "account": u.account,
                    "status": Status(u.status),
                }
            else:
                d = depts[a.dept_uuid]  # type: ignore[index]
                subject = {"type": SubjectType.DEPT, "id": str(d.uuid), "name": d.name}
            acl_out.append(
                {
                    "id": str(a.uuid),
                    "level": grant_level(a.level),
                    "subject": subject,
                    "include_sub": a.include_sub,
                    "source": AclSource(a.source),
                    "granted_by": users[a.granted_by].name
                    if a.granted_by and a.granted_by in users
                    else None,
                    "granted_app": app.name if a.source == AclSource.API else None,
                    "granted_at": iso(a.granted_at),
                }
            )
        names = {d.uuid: d.name for d in depts.values()}
        return {
            "id": str(obj.uuid),
            "data_code": dt.code,
            "data_type_name": dt.name,
            "app": app.name,
            "data_id": obj.data_id,
            "data_name": obj.data_name,
            "created_at": iso(obj.created_at),
            "my_level": level_name(level),
            "my_sources": describe(hits, names),
            # is_owner = 这条数据自己的 Owner；can_manage 还含编码级 Owner（管理台据此提示身份）
            "is_owner": any(isinstance(h, DataAcl) and h.level == Level.OWNER for h in hits),
            "can_manage": level == Level.OWNER,
            "acl": acl_out,
            "has_active_owner": not await self.owners.missing([obj.uuid]),
        }

    # ───────────────────────────── 开放接口：只限调用方应用自己的数据编码

    async def acl(self, app: App, *, data_code: str, data_id: str) -> builtins.list[AclOut]:
        await self.objects.require(app, data_code, data_id)
        return (await self.acl_batch(app, data_code=data_code, data_ids=[data_id]))[data_id]

    async def acl_batch(
        self, app: App, *, data_code: str, data_ids: Sequence[str]
    ) -> dict[str, builtins.list[AclOut]]:
        """每条数据的授权明细；还没登记的是空列表。"""
        dt = await self.objects.type_of(app, data_code)
        objects = await self.objects.many(dt, data_ids)
        ids = {o.uuid: o.data_id for o in objects.values()}
        rows = list(
            await self.session.scalars(
                select(DataAcl)
                .where(DataAcl.data_object_uuid.in_(list(ids)))
                .order_by(DataAcl.level.desc(), DataAcl.id)
            )
        )
        out: dict[str, list[AclOut]] = {i: [] for i in data_ids}
        for row, view in zip(rows, await acl_views(self.session, rows), strict=True):
            out[ids[row.data_object_uuid]].append(view)
        return out

    async def app_holders(
        self, app: App, *, data_code: str, data_id: str, min_level: Any
    ) -> builtins.list[HolderOut]:
        """实际拥有者：把部门授权展开为用户，取最高级别；只含未停用用户。"""
        obj = await self.objects.require(app, data_code, data_id)
        lv = Level.parse(min_level or "READ")
        acl = list(
            await self.session.scalars(select(DataAcl).where(DataAcl.data_object_uuid == obj.uuid))
        )
        mapping = await self.subjects.expand(acl)
        if not mapping:
            return []
        users = {
            u.uuid: u
            for u in await self.session.scalars(
                select(User).where(User.uuid.in_(list(mapping)), User.status == Status.ACTIVE)
            )
        }
        names = await dept_names(self.session, acl)
        out: list[HolderOut] = []
        for uid, rows in mapping.items():
            u = users.get(uid)
            level = highest(rows)
            if u is None or level < lv:
                continue
            out.append(
                {
                    "user": {"id": str(u.uuid), "account": u.account, "name": u.name},
                    "permission": grant_level(level),
                    "sources": describe(rows, names),
                }
            )
        out.sort(key=lambda h: (-Level[h["permission"]], h["user"]["account"]))
        return out

    async def check(self, app: App, *, data_code: str, data_id: str, user: User) -> LevelOut:
        dt = await self.objects.type_of(app, data_code)
        obj = await self.objects.one(dt, data_id)
        if obj is None:
            # 还没登记成数据对象的（如登记前的存量）：编码级授权照样覆盖它
            type_level, type_hits = await self.levels.of_type(user, dt.uuid)
            return {
                "permission": level_name(type_level),
                "sources": await sources(self.session, type_hits),
            }
        level, hits = await self.levels.of(user, obj)
        return {"permission": level_name(level), "sources": await sources(self.session, hits)}

    async def check_batch(
        self, app: App, *, data_code: str, data_ids: Sequence[str], user: User
    ) -> dict[str, LevelName]:
        """用户对每条数据的有效级别（含编码级授权）→ {data_id: 级别}。"""
        dt = await self.objects.type_of(app, data_code)
        objects = await self.objects.many(dt, data_ids)
        levels = await self.levels.of_many(user, list(objects.values()))
        # 还没登记成数据对象的（如登记前的存量）：编码级授权照样覆盖它
        type_level, _ = await self.levels.of_type(user, dt.uuid)
        return {
            i: level_name(levels[objects[i].uuid][0] if i in objects else type_level)
            for i in data_ids
        }

    async def type_level(self, app: App, *, data_code: str, user: User) -> LevelOut:
        """用户对某编码下全部数据的级别（编码级授权）。应用据此判断「能不能看 / 管全部」。"""
        dt = await self.objects.type_of(app, data_code)
        level, hits = await self.levels.of_type(user, dt.uuid)
        return {"permission": level_name(level), "sources": await sources(self.session, hits)}

    async def type_levels(
        self, app: App, *, data_codes: Sequence[str], user: User
    ) -> dict[str, LevelName]:
        """用户在多个编码上的编码级授权 → {编码: 级别}。

        还没登记的编码回 NONE（没登记就不可能有授权）：调用方刚加了新编码、目录还没同步过来时，
        不该让它的整个授权快照失败。登记在别的应用名下的照样拒绝。
        """
        types = await self.objects.types_of(app, data_codes)
        hits = await self.levels.type_hits([user], [t.uuid for t in types.values()])
        return {
            c: level_name(highest(hits.get((user.uuid, types[c].uuid), ())))
            if c in types
            else "NONE"
            for c in data_codes
        }

    async def accessible(
        self,
        app: App,
        *,
        data_code: str,
        user: User,
        min_level: Any,
        page: Page,
        include_type: bool = True,
    ) -> AccessiblePageOut:
        """可访问的数据：有效级别（含编码级授权）≥ min。

        type_permission：编码级授权给的级别。≥ min 时该编码下全部数据都可访问 —— 应用里
        还没登记成数据对象的那些（如登记前的存量）也应按它放行。

        include_type=False：只看授给单条数据的 —— 应用要的是「成员」而不是「能访问」时用
        （如按团队成员同步代码仓协作者：管全部团队的人不是每个团队的成员）。
        """
        dt = await self.objects.type_of(app, data_code)
        lv = Level.parse(min_level or "READ")
        if user.status == Status.DISABLED:
            return {"items": [], "total": 0, "type_permission": "NONE"}
        type_level, _ = await self.levels.of_type(user, dt.uuid)
        effective_type = type_level if include_type else 0
        own = (
            select(DataAcl.data_object_uuid.label("obj"), func.max(DataAcl.level).label("level"))
            .where(await self.subjects.filter(DataAcl, user))
            .group_by(DataAcl.data_object_uuid)
            .subquery()
        )
        level = func.greatest(func.coalesce(own.c.level, 0), effective_type)
        stmt = (
            select(DataObject.data_id, level.label("level"))
            .outerjoin(own, own.c.obj == DataObject.uuid)
            .where(DataObject.data_type_uuid == dt.uuid, level >= lv)
        )
        total = await self.session.scalar(select(func.count()).select_from(stmt.subquery()))
        rows = (
            await self.session.execute(
                stmt.order_by(DataObject.data_id).offset(page.offset).limit(page.limit)
            )
        ).all()
        return {
            "total": total or 0,
            "items": [{"data_id": d, "permission": grant_level(lvl)} for d, lvl in rows],
            "type_permission": level_name(type_level),
        }

    async def accessible_batch(
        self, app: App, *, data_codes: Sequence[str], users: Sequence[User], min_level: Any
    ) -> dict[UUID, dict[str, AccessibleDataOut]]:
        """每个用户在每个编码上：授给单条数据的（≥ min），和编码级授权的级别。

        → {用户: {编码: {items: {data_id: 级别}, type_permission}}}
        ★ 编码级授权不展开成一条条数据（那是「全部」，可能很多）：type_permission ≥ min 就是全部都能
          访问。要展开、要分页的用 accessible。
        """
        found = await self.objects.types_of(app, data_codes)
        if len(found) != len(set(data_codes)):
            raise NotFound("DATA_TYPE_NOT_FOUND", "数据编码不存在")
        types = {t.uuid: c for c, t in found.items()}
        lv = Level.parse(min_level or "READ")
        out: dict[UUID, dict[str, AccessibleDataOut]] = {
            u.uuid: {c: {"items": {}, "type_permission": "NONE"} for c in types.values()}
            for u in users
        }
        able = [u for u in users if u.status != Status.DISABLED]
        own = await self.subjects.match(
            DataAcl,
            able,
            DataAcl.level >= lv,
            DataAcl.data_object_uuid.in_(
                select(DataObject.uuid).where(DataObject.data_type_uuid.in_(list(types)))
            ),
        )
        touched = {a.data_object_uuid for rows in own.values() for a in rows}
        objects = (
            {
                uid: (types[t], data_id)
                for uid, t, data_id in await self.session.execute(
                    select(DataObject.uuid, DataObject.data_type_uuid, DataObject.data_id).where(
                        DataObject.uuid.in_(touched)
                    )
                )
            }
            if touched
            else {}
        )
        for uid, rows in own.items():
            best: dict[UUID, int] = {}
            for a in rows:
                best[a.data_object_uuid] = max(a.level, best.get(a.data_object_uuid, 0))
            for obj_uuid, level in best.items():
                code, data_id = objects[obj_uuid]
                out[uid][code]["items"][data_id] = grant_level(level)
        for (uid, type_uuid), hits in (await self.levels.type_hits(users, types)).items():
            out[uid][types[type_uuid]]["type_permission"] = level_name(highest(hits))
        return out
