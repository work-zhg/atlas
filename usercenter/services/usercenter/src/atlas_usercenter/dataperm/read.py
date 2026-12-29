from __future__ import annotations

import builtins
from collections import defaultdict
from collections.abc import Sequence
from typing import Any, NotRequired, TypedDict
from uuid import UUID

from atlas_base import iso, localize
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..common import Page
from ..db.models import App, DataAcl, DataObject, DataType, DataTypeAcl, Dept, User
from ..directory.subjects import SubjectResolver
from ..errors import Forbidden, Invalid, NotFound
from ..i18n import t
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
    owners: list[str]
    user_grants: int
    dept_grants: int
    created_at: str


class DataGrantSubject(TypedDict):
    type: SubjectType
    id: str
    name: str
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

    items: dict[str, GrantLevel]
    type_permission: LevelName


class DataCounts(TypedDict):
    """数据权限页几个页签后面的数字。"""

    mine: int
    access: int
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
        return int(
            await self.session.scalar(
                select(func.count()).select_from(DataAcl).where(DataAcl.dept_uuid == dept_uuid)
            )
            or 0
        )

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
                raise Forbidden("PERMISSION_DENIED", t("operation.missingDataView"))
        else:
            raise Invalid("VALIDATION_FAILED", t("data.scopeInvalid"))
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
        apps = {a.uuid: a.said("name") for a in await self.session.scalars(select(App))}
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
                    "data_type_name": dt.said("name"),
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
        obj = (
            await self.session.execute(select(DataObject).where(DataObject.uuid == obj_uuid))
        ).scalar_one_or_none()
        if obj is None:
            raise NotFound("DATA_NOT_FOUND", t("data.notFound"))
        level, hits = await self.levels.of(me, obj)
        if level == 0 and not can_view_all:
            raise Forbidden("PERMISSION_DENIED", t("data.noPermission"))
        return obj, level, hits

    async def holders(
        self, me: User, obj_uuid: UUID, *, can_view_all: bool, page: Page
    ) -> DataHolderPageOut:
        obj, _, _ = await self._visible(me, obj_uuid, can_view_all=can_view_all)
        acl = list(
            await self.session.scalars(select(DataAcl).where(DataAcl.data_object_uuid == obj.uuid))
        )
        granted = await self.subjects.expand(acl)
        if not granted:
            return {"items": [], "total": 0}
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
                    "dept": depts[d]
                    if (d := users[uid].dept_uuid)
                    else localize(t("digital.name")),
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
                    "granted_app": app.said("name") if a.source == AclSource.API else None,
                    "granted_at": iso(a.granted_at),
                }
            )
        names = {d.uuid: d.name for d in depts.values()}
        return {
            "id": str(obj.uuid),
            "data_code": dt.code,
            "data_type_name": dt.said("name"),
            "app": app.said("name"),
            "data_id": obj.data_id,
            "data_name": obj.data_name,
            "created_at": iso(obj.created_at),
            "my_level": level_name(level),
            "my_sources": describe(hits, names),
            "is_owner": any(isinstance(h, DataAcl) and h.level == Level.OWNER for h in hits),
            "can_manage": level == Level.OWNER,
            "acl": acl_out,
            "has_active_owner": not await self.owners.missing([obj.uuid]),
        }

    async def acl(self, app: App, *, data_code: str, data_id: str) -> builtins.list[AclOut]:
        await self.objects.require(app, data_code, data_id)
        return (await self.acl_batch(app, data_code=data_code, data_ids=[data_id]))[data_id]

    async def acl_batch(
        self, app: App, *, data_code: str, data_ids: Sequence[str]
    ) -> dict[str, builtins.list[AclOut]]:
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

    async def rosters(
        self, app: App, *, data_code: str, data_ids: Sequence[str]
    ) -> dict[str, dict[str, GrantLevel]]:
        dt = await self.objects.type_of(app, data_code)
        objects = await self.objects.many(dt, data_ids)
        own = list(
            await self.session.scalars(
                select(DataAcl).where(
                    DataAcl.data_object_uuid.in_([o.uuid for o in objects.values()])
                )
            )
        )
        whole = list(
            await self.session.scalars(
                select(DataTypeAcl).where(DataTypeAcl.data_type_uuid == dt.uuid)
            )
        )
        granted = await self.subjects.expand([*own, *whole])
        people = await self.session.scalars(
            select(User).where(User.uuid.in_(list(granted)), User.status == Status.ACTIVE)
        )
        ids = {o.uuid: o.data_id for o in objects.values()}
        out: dict[str, dict[str, GrantLevel]] = {i: {} for i in ids.values()}
        for user in people:
            every = highest(
                a for a in granted[user.uuid] if isinstance(a, DataTypeAcl) and not user.is_digital
            )
            best = dict.fromkeys(ids, every)
            for a in granted[user.uuid]:
                if isinstance(a, DataAcl):
                    best[a.data_object_uuid] = max(best[a.data_object_uuid], a.level)
            for obj_uuid, level in best.items():
                if level:
                    out[ids[obj_uuid]][str(user.uuid)] = grant_level(level)
        return out

    async def check(self, app: App, *, data_code: str, data_id: str, user: User) -> LevelOut:
        dt = await self.objects.type_of(app, data_code)
        obj = await self.objects.one(dt, data_id)
        if obj is None:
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
        dt = await self.objects.type_of(app, data_code)
        objects = await self.objects.many(dt, data_ids)
        levels = await self.levels.of_many(user, list(objects.values()))
        type_level, _ = await self.levels.of_type(user, dt.uuid)
        return {
            i: level_name(levels[objects[i].uuid][0] if i in objects else type_level)
            for i in data_ids
        }

    async def type_level(self, app: App, *, data_code: str, user: User) -> LevelOut:
        dt = await self.objects.type_of(app, data_code)
        level, hits = await self.levels.of_type(user, dt.uuid)
        return {"permission": level_name(level), "sources": await sources(self.session, hits)}

    async def type_levels(
        self, app: App, *, data_codes: Sequence[str], user: User
    ) -> dict[str, LevelName]:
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
        found = await self.objects.types_of(app, data_codes)
        if len(found) != len(set(data_codes)):
            raise NotFound("DATA_TYPE_NOT_FOUND", t("dataType.notFound"))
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
