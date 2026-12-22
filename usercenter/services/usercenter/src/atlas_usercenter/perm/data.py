"""权限管理 · 数据授权（权限设计 §10、§11）。

级别：只读(1) < 读写(2) < Owner(3)；多来源取最高。只有对该数据有效级别为 Owner 的人能改授权；
任何修改后至少保留一名未停用的 Owner。应用以自身身份只能「写入首个 Owner」和「清理整条数据」，
其他修改必须带 operator 且其为 Owner —— 应用无法绕过 Owner 规则。

两个粒度，同属数据权限领域（不经角色 / 操作码）：
  数据授权       uc_data_acl       对某一条数据
  数据编码级授权 uc_data_type_acl  对某编码下的全部数据（如「全部智能体 · Owner」）
对某条数据的有效级别 = max(两者)。编码级授权不计入「至少保留一名 Owner」，也不进持有人列表 ——
它是对全部数据的兜底管理，不是某条数据的成员。

★ 判权、读授权、写授权都按「一批」写（一批数据、一批用户、一批编码），查询条数固定；单条的接口是
  一批里只有一个的特例，规则只有一份。业务系统不许循环调单条接口，用 /batch 那几个。
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy import delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..audit import Actor, record
from ..common import Page
from ..db.models import App, DataAcl, DataObject, DataType, DataTypeAcl, Dept, User
from ..errors import Conflict, Forbidden, Invalid, NotFound
from ..states import AclSource, Status, SubjectType, UserType
from .effective import dept_chain, expand_subjects, match_users, subject_filter

__all__ = ["LEVELS", "DataService", "ObjectGrants", "Subject", "level_name"]

LEVELS = {"READ": 1, "WRITE": 2, "OWNER": 3}
_NAMES = {1: "READ", 2: "WRITE", 3: "OWNER"}

#: 授权对象：("user" | "dept", uuid)
type Subject = tuple[str, UUID]
type Hits = list[DataAcl | DataTypeAcl]


@dataclass(frozen=True)
class ObjectGrants:
    """开放接口一次写入里的一条数据：标识、名字、要写的授权 (级别, 对象, 含下级)。"""

    data_id: str
    data_name: str | None
    grants: list[tuple[Any, Subject, bool]]


_LABELS = {1: "只读", 2: "读写", 3: "Owner"}


def level_name(level: int | None) -> str:
    return _NAMES.get(level or 0, "NONE")


def _max_level(hits: Iterable[Any]) -> int:
    return max((a.level for a in hits), default=0)


def _parse_level(value: Any) -> int:
    if isinstance(value, int) and value in _NAMES:
        return value
    level = LEVELS.get(str(value or "").upper())
    if level is None:
        raise Invalid("LEVEL_INVALID", "权限级别只能是 READ / WRITE / OWNER")
    return level


def _on_subjects(model: Any, subjects: Iterable[Subject]) -> Any:
    """授权表里落在这些对象上的行。"""
    items = list(subjects)
    return or_(
        model.user_uuid.in_({sid for st, sid in items if st == "user"}),
        model.dept_uuid.in_({sid for st, sid in items if st == "dept"}),
    )


class DataService:
    def __init__(self, session: AsyncSession, actor: Actor) -> None:
        self.session = session
        self.actor = actor

    # ───────────────────────────── 计算

    async def _user_filter(self, user: User, model: Any = DataAcl):  # type: ignore[no-untyped-def]
        chain = await dept_chain(self.session, user.dept_uuid)
        return subject_filter(model, user.uuid, user.dept_uuid, chain[:-1])

    async def _type_hits(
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
            hits = await match_users(
                self.session, DataTypeAcl, able, DataTypeAcl.data_type_uuid.in_(types)
            )
            for uid, rows in hits.items():
                for r in rows:
                    out[(uid, r.data_type_uuid)].append(r)
        return out

    async def type_level_of(
        self, user: User, data_type_uuid: UUID
    ) -> tuple[int, list[DataTypeAcl]]:
        """数据编码级：用户对该编码下全部数据的级别。"""
        hits = (await self._type_hits([user], [data_type_uuid])).get((user.uuid, data_type_uuid))
        return _max_level(hits or ()), hits or []

    async def levels_of(
        self, user: User, objects: Sequence[DataObject]
    ) -> dict[UUID, tuple[int, Hits]]:
        """用户对每条数据的有效级别 = max(这条数据的授权, 它所属编码的授权)。"""
        if user.status == Status.DISABLED or not objects:
            return {o.uuid: (0, []) for o in objects}
        ids = [o.uuid for o in objects]
        own: dict[UUID, Hits] = defaultdict(list)
        matched = await match_users(
            self.session, DataAcl, [user], DataAcl.data_object_uuid.in_(ids)
        )
        for a in matched[user.uuid]:
            own[a.data_object_uuid].append(a)
        by_type = await self._type_hits([user], {o.data_type_uuid for o in objects})
        out: dict[UUID, tuple[int, Hits]] = {}
        for o in objects:
            hits: Hits = [*own.get(o.uuid, ()), *by_type.get((user.uuid, o.data_type_uuid), ())]
            out[o.uuid] = (_max_level(hits), hits)
        return out

    async def level_of(self, user: User, obj: DataObject) -> tuple[int, Hits]:
        return (await self.levels_of(user, [obj]))[obj.uuid]

    async def _without_active_owner(self, obj_uuids: Iterable[UUID]) -> set[UUID]:
        """这些数据里，哪些已经没有未停用的 Owner。"""
        ids = set(obj_uuids)
        owners = list(
            await self.session.scalars(
                select(DataAcl).where(DataAcl.data_object_uuid.in_(ids), DataAcl.level == 3)
            )
        )
        users = await expand_subjects(self.session, owners)
        if users:
            active = await self.session.scalars(
                select(User.uuid).where(User.uuid.in_(list(users)), User.status == Status.ACTIVE)
            )
            ids -= {a.data_object_uuid for uid in active for a in users[uid]}
        return ids

    async def _lock(self, obj_uuids: Iterable[UUID]) -> dict[UUID, DataObject]:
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

    async def _lock_one(self, obj_uuid: UUID) -> DataObject:
        return (await self._lock([obj_uuid]))[obj_uuid]

    async def _guard_owner(self, *obj_uuids: UUID) -> None:
        await self.session.flush()
        if await self._without_active_owner(obj_uuids):
            raise Conflict("LAST_DATA_OWNER", "至少保留一名可用的 Owner")

    async def _require_owner(
        self, user: User, *objects: DataObject, code: str = "NOT_DATA_OWNER"
    ) -> None:
        """修改授权：对每条数据的有效级别都为 Owner（含该编码的编码级 Owner）。"""
        levels = await self.levels_of(user, objects)
        if any(level < 3 for level, _ in levels.values()):
            raise Forbidden(code, "只有 Owner 可以修改这条数据的授权")

    async def _dept_names(self, hits: Iterable[Any]) -> dict[UUID, str]:
        ids = {a.dept_uuid for a in hits if a.dept_uuid is not None}
        if not ids:
            return {}
        rows = await self.session.execute(select(Dept.uuid, Dept.name).where(Dept.uuid.in_(ids)))
        return dict(rows.tuples().all())

    @staticmethod
    def _describe(hits: Iterable[Any], dept_names: dict[UUID, str]) -> list[dict[str, Any]]:
        """授权来源。scope：data = 授给这条数据；data_type = 授给它所属编码下的全部数据。"""
        out = []
        for a in hits:
            scope = "data_type" if isinstance(a, DataTypeAcl) else "data"
            if a.subject_type == SubjectType.USER:
                out.append({"type": "USER", "level": level_name(a.level), "scope": scope})
            else:
                out.append(
                    {
                        "type": "DEPT",
                        "dept": dept_names.get(a.dept_uuid),
                        "include_sub": a.include_sub,
                        "level": level_name(a.level),
                        "scope": scope,
                    }
                )
        return out

    async def _sources(self, hits: Sequence[Any]) -> list[dict[str, Any]]:
        return self._describe(hits, await self._dept_names(hits))

    # ───────────────────────────── 授权写入（管理台与开放接口共用）

    async def _subjects(self, subjects: Sequence[Subject]) -> list[str]:
        """核对授权对象都存在，返回名字（按传进来的次序）。"""
        if any(st not in SubjectType for st, _ in subjects):
            raise Invalid("VALIDATION_FAILED", "授权对象类型只能是 user 或 dept")
        names: dict[Subject, str] = {}
        for kind, model, missing in (
            ("user", User, "用户不存在"),
            ("dept", Dept, "部门不存在"),
        ):  # 固定两类，各查一次
            ids = {sid for st, sid in subjects if st == kind}
            if not ids:
                continue
            rows = await self.session.execute(
                select(model.uuid, model.name).where(model.uuid.in_(ids))
            )
            names |= {(kind, uid): name for uid, name in rows}
            if not all((kind, i) in names for i in ids):
                raise Invalid("SUBJECT_NOT_FOUND", missing)
        return [names[s] for s in subjects]

    async def _upsert(
        self,
        grants: dict[UUID, list[tuple[int, Subject, bool]]],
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
                    _on_subjects(DataAcl, [s for gs in grants.values() for _, s, _ in gs]),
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

    async def _obj_labels(self, objects: Iterable[DataObject]) -> dict[UUID, str]:
        """审计里显示的名字：编码 · 数据名。"""
        rows = list(objects)
        codes = dict(
            (
                await self.session.execute(
                    select(DataType.uuid, DataType.code).where(
                        DataType.uuid.in_({o.data_type_uuid for o in rows})
                    )
                )
            )
            .tuples()
            .all()
        )
        return {o.uuid: f"{codes[o.data_type_uuid]} · {o.data_name or o.data_id}" for o in rows}

    async def _obj_label(self, obj: DataObject) -> str:
        return (await self._obj_labels([obj]))[obj.uuid]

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
    ) -> dict[str, Any]:
        # ★ 管理台会话只属于未停用用户（auth.resolve 已拒绝停用账号），这里无需再判停用
        lvl = (
            select(DataAcl.data_object_uuid.label("obj"), func.max(DataAcl.level).label("level"))
            .where(await self._user_filter(me))
            .group_by(DataAcl.data_object_uuid)
            .subquery()
        )
        stmt = (
            select(DataObject, DataType, lvl.c.level)
            .join(DataType, DataType.uuid == DataObject.data_type_uuid)
            .outerjoin(lvl, lvl.c.obj == DataObject.uuid)
        )
        if scope == "mine":
            stmt = stmt.where(lvl.c.level == 3)
        elif scope == "access":
            stmt = stmt.where(lvl.c.level.in_([1, 2]))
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
        owners = await self._owner_names([a for rs in acl_of.values() for a in rs])
        items = []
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
                    "created_at": obj.created_at.isoformat(),
                }
            )
        counts = {
            "mine": int(
                await self.session.scalar(
                    select(func.count()).select_from(lvl).where(lvl.c.level == 3)
                )
                or 0
            ),
            "access": int(
                await self.session.scalar(
                    select(func.count()).select_from(lvl).where(lvl.c.level.in_([1, 2]))
                )
                or 0
            ),
        }
        if can_view_all:
            counts["all"] = int(
                await self.session.scalar(select(func.count()).select_from(DataObject)) or 0
            )
        return {"total": total, "items": items, "counts": counts}

    async def of_user(self, user: User, page: Page) -> dict[str, Any]:
        """这个人能访问的数据（授给单条数据的，和整类授权），用户详情「权限」分页用。

        整类授权单独给出（types），不把「全部」展开成一条条数据。
        """
        if user.status == Status.DISABLED:
            return {"total": 0, "items": [], "types": []}
        lvl = (
            select(DataAcl.data_object_uuid.label("obj"), func.max(DataAcl.level).label("level"))
            .where(await self._user_filter(user))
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
        type_hits = await match_users(self.session, DataTypeAcl, [user])
        best: dict[UUID, int] = {}
        for a in [] if user.is_digital else type_hits[user.uuid]:
            best[a.data_type_uuid] = max(a.level, best.get(a.data_type_uuid, 0))
        types = (
            list(await self.session.scalars(select(DataType).where(DataType.uuid.in_(list(best)))))
            if best
            else []
        )
        return {
            "total": total,
            "items": [
                {
                    "id": str(obj.uuid),
                    "data_code": dt.code,
                    "data_name": obj.data_name or obj.data_id,
                    # 整类授权更高的按整类算
                    "level": level_name(max(level, best.get(dt.uuid, 0))),
                }
                for obj, dt, level in rows
            ],
            "types": [
                {"data_code": t.code, "name": t.name, "level": level_name(best[t.uuid])}
                for t in types
            ],
        }

    async def _owner_names(self, acl: Iterable[DataAcl]) -> dict[UUID, list[str]]:
        """{数据: 未停用的 Owner 的名字}。"""
        owners = await expand_subjects(self.session, [a for a in acl if a.level == 3])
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

    async def _visible(
        self, me: User, obj_uuid: UUID, *, can_view_all: bool
    ) -> tuple[DataObject, int, list[Any]]:
        """这条数据、我的级别、级别从哪来；看不到的抛 403。"""
        obj = (
            await self.session.execute(select(DataObject).where(DataObject.uuid == obj_uuid))
        ).scalar_one_or_none()
        if obj is None:
            raise NotFound("DATA_NOT_FOUND", "数据不存在")
        level, hits = await self.level_of(me, obj)
        if level == 0 and not can_view_all:
            raise Forbidden("PERMISSION_DENIED", "没有这条数据的权限")
        return obj, level, hits

    async def holders(
        self, me: User, obj_uuid: UUID, *, can_view_all: bool, page: Page
    ) -> dict[str, Any]:
        """实际能访问的人（停用的不算），级别高的在前。授给一个大部门时就是整个部门，所以分页。"""
        obj, _, _ = await self._visible(me, obj_uuid, can_view_all=can_view_all)
        acl = list(
            await self.session.scalars(select(DataAcl).where(DataAcl.data_object_uuid == obj.uuid))
        )
        granted = await expand_subjects(self.session, acl)
        if not granted:
            return {"items": [], "total": 0}
        # 级别是算出来的，库里排不了序：只取账号来排，一页的人再取详情
        accounts = await self.session.execute(
            select(User.uuid, User.account).where(
                User.uuid.in_(list(granted)), User.status != Status.DISABLED
            )
        )
        ordered = sorted(accounts, key=lambda r: (-_max_level(granted[r.uuid]), r.account))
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
                    "dept": depts[users[uid].dept_uuid] if users[uid].dept_uuid else "数字员工",
                    "level": level_name(_max_level(granted[uid])),
                    "sources": self._describe(granted[uid], depts),
                }
                for uid in shown
            ],
            "total": len(ordered),
        }

    async def detail(self, me: User, obj_uuid: UUID, *, can_view_all: bool) -> dict[str, Any]:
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
        acl_out = []
        for a in acl:
            if a.subject_type == SubjectType.USER:
                u = users[a.user_uuid]  # type: ignore[index]
                subject = {
                    "type": "user",
                    "id": str(u.uuid),
                    "name": u.name,
                    "account": u.account,
                    "status": u.status,
                }
            else:
                d = depts[a.dept_uuid]  # type: ignore[index]
                subject = {"type": "dept", "id": str(d.uuid), "name": d.name}
            acl_out.append(
                {
                    "id": str(a.uuid),
                    "level": level_name(a.level),
                    "subject": subject,
                    "include_sub": a.include_sub,
                    "source": a.source,
                    "granted_by": users[a.granted_by].name
                    if a.granted_by and a.granted_by in users
                    else None,
                    "granted_app": app.name if a.source == AclSource.API else None,
                    "granted_at": a.granted_at.isoformat(),
                }
            )
        dept_names = {d.uuid: d.name for d in depts.values()}
        return {
            "id": str(obj.uuid),
            "data_code": dt.code,
            "data_type_name": dt.name,
            "app": app.name,
            "data_id": obj.data_id,
            "data_name": obj.data_name,
            "created_at": obj.created_at.isoformat(),
            "my_level": level_name(level),
            "my_sources": self._describe(hits, dept_names),
            # is_owner = 这条数据自己的 Owner；can_manage 还含编码级 Owner（管理台据此提示身份）
            "is_owner": any(isinstance(h, DataAcl) and h.level == 3 for h in hits),
            "can_manage": level == 3,
            "acl": acl_out,
            "has_active_owner": not await self._without_active_owner([obj.uuid]),
        }

    async def add_acl(
        self,
        me: User,
        obj_uuid: UUID,
        level: Any,
        subjects: list[tuple[str, UUID]],
        include_sub: bool,
    ) -> dict[str, int]:
        obj = await self._lock_one(obj_uuid)
        await self._require_owner(me, obj)
        lv = _parse_level(level)
        names = await self._subjects(subjects)
        added, updated = await self._upsert(
            {obj.uuid: [(lv, s, include_sub) for s in subjects]}, source=AclSource.MANUAL
        )
        await self._guard_owner(obj.uuid)
        record(
            self.session,
            self.actor,
            "data_acl.add",
            "data",
            obj.uuid,
            await self._obj_label(obj),
            level=_LABELS[lv],
            subjects=names,
        )
        return {"added": added, "updated": updated}

    async def _acl(self, acl_uuid: UUID) -> DataAcl:
        a = (
            await self.session.execute(select(DataAcl).where(DataAcl.uuid == acl_uuid))
        ).scalar_one_or_none()
        if a is None:
            raise NotFound("DATA_ACL_NOT_FOUND", "数据授权不存在")
        return a

    async def update_acl(
        self, me: User, acl_uuid: UUID, *, level: Any = None, include_sub: bool | None = None
    ) -> None:
        a = await self._acl(acl_uuid)
        obj = await self._lock_one(a.data_object_uuid)
        await self._require_owner(me, obj)
        changes: dict[str, Any] = {}
        if level is not None:
            lv = _parse_level(level)
            if lv != a.level:
                changes["level"] = [_LABELS[a.level], _LABELS[lv]]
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
        await self._guard_owner(obj.uuid)
        if changes:
            record(
                self.session,
                self.actor,
                "data_acl.update",
                "data",
                obj.uuid,
                await self._obj_label(obj),
                changes=changes,
            )

    async def delete_acl(self, me: User, acl_uuid: UUID) -> None:
        await self._revoke(me, [await self._acl(acl_uuid)])

    async def _revoke(self, me: User, rows: Sequence[DataAcl]) -> None:
        """收回一批授权（可以落在不同的数据上）：操作人要是每条数据的 Owner，收完都还有 Owner。"""
        if not rows:
            return
        objects = await self._lock({a.data_object_uuid for a in rows})
        await self._require_owner(me, *objects.values())
        await self.session.execute(delete(DataAcl).where(DataAcl.uuid.in_([a.uuid for a in rows])))
        await self._guard_owner(*objects)
        for uuid, label in (await self._obj_labels(objects.values())).items():
            record(
                self.session,
                self.actor,
                "data_acl.delete",
                "data",
                uuid,
                label,
                count=sum(1 for a in rows if a.data_object_uuid == uuid),
            )

    # ───────────────────────────── 开放接口

    async def _types_of_app(self, app: App, data_codes: Iterable[str]) -> dict[str, DataType]:
        """{编码: 数据编码}；没登记的不在结果里，登记在别的应用名下的报错。"""
        rows = {
            t.code: t
            for t in await self.session.scalars(
                select(DataType).where(DataType.code.in_(set(data_codes)))
            )
        }
        if any(t.app_uuid != app.uuid for t in rows.values()):
            raise Forbidden("DATA_TYPE_NOT_OWNED", "数据编码不属于调用方应用")
        return rows

    async def _type_of_app(self, app: App, data_code: str) -> DataType:
        dt = (await self._types_of_app(app, [data_code])).get(data_code)
        if dt is None:
            raise NotFound("DATA_TYPE_NOT_FOUND", "数据编码不存在")
        return dt

    async def _objects(self, dt: DataType, data_ids: Iterable[str]) -> dict[str, DataObject]:
        """{data_id: 数据}；还没登记的不在结果里。"""
        rows = await self.session.scalars(
            select(DataObject).where(
                DataObject.data_type_uuid == dt.uuid, DataObject.data_id.in_(set(data_ids))
            )
        )
        return {o.data_id: o for o in rows}

    async def _object(self, dt: DataType, data_id: str) -> DataObject | None:
        return (await self._objects(dt, [data_id])).get(data_id)

    async def open_write_batch(
        self,
        app: App,
        *,
        data_code: str,
        data_id: str,
        data_name: str | None,
        grants: list[tuple[Any, Subject, bool]],
        operator: User | None,
    ) -> dict[str, Any]:
        """给一条数据写入一条或多条授权（open_write_objects 的特例）。"""
        res = await self.open_write_objects(
            app,
            data_code=data_code,
            objects=[ObjectGrants(data_id, data_name, grants)],
            operator=operator,
        )
        one = res["items"][0]
        return {
            "data_object_id": one["data_object_id"],
            "data_object_created": one["created"],
            "added": res["added"],
            "updated": res["updated"],
        }

    async def open_write_objects(
        self,
        app: App,
        *,
        data_code: str,
        objects: Sequence[ObjectGrants],
        operator: User | None,
    ) -> dict[str, Any]:
        """给一条或多条数据写入授权，在一个事务里：有一条不合规就都不写。

        ★ 数据还没有任何授权时（创建场景），应用可以不带 operator 一次写入多条，
          但其中至少一条是 OWNER；
          已有授权时必须带 operator，且其为 Owner 或数据管理员 —— 应用无法绕过 Owner 规则。
        """
        if not objects or any(not o.grants for o in objects):
            raise Invalid("VALIDATION_FAILED", "至少给出一条授权")
        dt = await self._type_of_app(app, data_code)
        want: dict[str, ObjectGrants] = {}
        for o in objects:
            data_id = (o.data_id or "").strip()
            if not data_id or len(data_id) > 64:
                raise Invalid("VALIDATION_FAILED", "data_id 必填，最长 64 字符")
            if data_id in want:
                raise Invalid("VALIDATION_FAILED", f"data_id 重复：{data_id}")
            want[data_id] = o
        parsed = {
            i: [(_parse_level(p), subj, sub) for p, subj, sub in o.grants] for i, o in want.items()
        }
        await self._subjects([subj for rows in parsed.values() for _, subj, _ in rows])
        found = await self._objects(dt, want)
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
        await self._lock(o.uuid for o in found.values())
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
            await self._require_owner(
                operator, *(o for o in found.values() if o.uuid in granted), code="OWNER_REQUIRED"
            )
        for i, rows in parsed.items():
            obj = found[i]
            if obj.uuid not in granted and not any(lv == 3 for lv, _, _ in rows):
                raise Invalid("OWNER_REQUIRED", "数据的第一次授权中必须至少有一条 OWNER")
            name = (want[i].data_name or "").strip()[:100]
            if name and not obj.data_name:
                obj.data_name = name
        added, updated = await self._upsert(
            {found[i].uuid: rows for i, rows in parsed.items()},
            source=AclSource.API,
            app_uuid=app.uuid,
        )
        await self._guard_owner(*(o.uuid for o in found.values()))
        labels = await self._obj_labels(found.values())
        for i, rows in parsed.items():
            record(
                self.session,
                Actor.app(app.uuid),
                "data_acl.api_write",
                "data",
                found[i].uuid,
                labels[found[i].uuid],
                grants=[_LABELS[lv] for lv, _, _ in rows],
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

    async def _object_of_app(self, app: App, data_code: str, data_id: str) -> DataObject:
        dt = await self._type_of_app(app, data_code)
        obj = await self._object(dt, data_id)
        if obj is None:
            raise NotFound("DATA_NOT_FOUND", "数据不存在")
        return obj

    async def _acl_view(self, rows: Sequence[Any]) -> list[dict[str, Any]]:
        users = {
            u.uuid: u
            for u in await self.session.scalars(
                select(User).where(User.uuid.in_({a.user_uuid for a in rows if a.user_uuid}))
            )
        }
        depts = {
            d.uuid: d
            for d in await self.session.scalars(
                select(Dept).where(Dept.uuid.in_({a.dept_uuid for a in rows if a.dept_uuid}))
            )
        }
        out = []
        for a in rows:
            if a.subject_type == SubjectType.USER:
                u = users[a.user_uuid]  # type: ignore[index]
                subject = {
                    "type": "USER",
                    "id": str(u.uuid),
                    "account": u.account,
                    "name": u.name,
                    "status": u.status,
                    # 数字员工（Agent）：共享面板据此标出、提示「等于共享给它的所有使用者」
                    "user_type": u.user_type,
                }
            else:
                d = depts[a.dept_uuid]  # type: ignore[index]
                subject = {"type": "DEPT", "id": str(d.uuid), "name": d.name}
            out.append(
                {
                    "id": str(a.uuid),
                    "permission": level_name(a.level),
                    "subject": subject,
                    "include_sub": a.include_sub,
                    # 编码级授权只在管理台维护，没有 api 来源
                    "source": getattr(a, "source", "manual"),
                    "granted_at": a.granted_at.isoformat(),
                }
            )
        return out

    async def open_acl(self, app: App, *, data_code: str, data_id: str) -> list[dict[str, Any]]:
        await self._object_of_app(app, data_code, data_id)
        return (await self.open_acl_batch(app, data_code=data_code, data_ids=[data_id]))[data_id]

    async def open_acl_batch(
        self, app: App, *, data_code: str, data_ids: Sequence[str]
    ) -> dict[str, list[dict[str, Any]]]:
        """每条数据的授权明细；还没登记的是空列表。"""
        dt = await self._type_of_app(app, data_code)
        objects = await self._objects(dt, data_ids)
        ids = {o.uuid: o.data_id for o in objects.values()}
        rows = list(
            await self.session.scalars(
                select(DataAcl)
                .where(DataAcl.data_object_uuid.in_(list(ids)))
                .order_by(DataAcl.level.desc(), DataAcl.id)
            )
        )
        out: dict[str, list[dict[str, Any]]] = {i: [] for i in data_ids}
        for row, view in zip(rows, await self._acl_view(rows), strict=True):
            out[ids[row.data_object_uuid]].append(view)
        return out

    async def open_holders(
        self, app: App, *, data_code: str, data_id: str, min_level: Any
    ) -> list[dict[str, Any]]:
        """实际拥有者：把部门授权展开为用户，取最高级别；只含未停用用户。"""
        obj = await self._object_of_app(app, data_code, data_id)
        lv = _parse_level(min_level or "READ")
        acl = list(
            await self.session.scalars(select(DataAcl).where(DataAcl.data_object_uuid == obj.uuid))
        )
        mapping = await expand_subjects(self.session, acl)
        if not mapping:
            return []
        users = {
            u.uuid: u
            for u in await self.session.scalars(
                select(User).where(User.uuid.in_(list(mapping)), User.status == Status.ACTIVE)
            )
        }
        dept_names = await self._dept_names(acl)
        out = []
        for uid, rows in mapping.items():
            u = users.get(uid)
            level = _max_level(rows)
            if u is None or level < lv:
                continue
            out.append(
                {
                    "user": {"id": str(u.uuid), "account": u.account, "name": u.name},
                    "permission": level_name(level),
                    "sources": self._describe(rows, dept_names),
                }
            )
        out.sort(key=lambda h: (-LEVELS[h["permission"]], h["user"]["account"]))
        return out

    async def _acls_of_app(self, app: App, acl_uuids: Iterable[UUID]) -> list[DataAcl]:
        """这些授权，要都落在调用方自己的数据编码上。查不到的（已经收回了）不在结果里。"""
        rows = (
            await self.session.execute(
                select(DataAcl, DataType.app_uuid)
                .join(DataObject, DataObject.uuid == DataAcl.data_object_uuid)
                .join(DataType, DataType.uuid == DataObject.data_type_uuid)
                .where(DataAcl.uuid.in_(set(acl_uuids)))
            )
        ).tuples()
        out = []
        for acl, app_uuid in rows:
            if app_uuid != app.uuid:
                raise Forbidden("DATA_TYPE_NOT_OWNED", "数据编码不属于调用方应用")
            out.append(acl)
        return out

    async def _acl_of_app(self, app: App, acl_uuid: UUID) -> DataAcl:
        rows = await self._acls_of_app(app, [acl_uuid])
        if not rows:
            raise NotFound("DATA_ACL_NOT_FOUND", "数据授权不存在")
        return rows[0]

    async def open_update_acl(
        self,
        app: App,
        acl_uuid: UUID,
        operator: User,
        *,
        level: Any = None,
        include_sub: bool | None = None,
    ) -> None:
        await self._acl_of_app(app, acl_uuid)
        await self.update_acl(operator, acl_uuid, level=level, include_sub=include_sub)

    async def open_delete_acl(self, app: App, acl_uuid: UUID, operator: User) -> None:
        await self._revoke(operator, [await self._acl_of_app(app, acl_uuid)])

    async def open_revoke_batch(
        self, app: App, acl_uuids: Sequence[UUID], operator: User
    ) -> dict[str, int]:
        """收回一批授权。已经不在的跳过（重试不报错）。"""
        rows = await self._acls_of_app(app, acl_uuids)
        await self._revoke(operator, rows)
        return {"revoked": len(rows)}

    async def open_rename(self, app: App, *, data_code: str, data_id: str, data_name: str) -> None:
        obj = await self._object_of_app(app, data_code, data_id)
        name = (data_name or "").strip()[:100]
        if not name:
            raise Invalid("VALIDATION_FAILED", "data_name 不能为空")
        if name != obj.data_name:
            old, obj.data_name = obj.data_name, name
            record(
                self.session, Actor.app(app.uuid), "data.rename", "data", obj.uuid, name, old=old
            )
            await self.session.flush()

    async def open_check(
        self, app: App, *, data_code: str, data_id: str, user: User
    ) -> dict[str, Any]:
        dt = await self._type_of_app(app, data_code)
        obj = await self._object(dt, data_id)
        if obj is None:
            # 还没登记成数据对象的（如登记前的存量）：编码级授权照样覆盖它
            type_level, type_hits = await self.type_level_of(user, dt.uuid)
            return {"permission": level_name(type_level), "sources": await self._sources(type_hits)}
        level, hits = await self.level_of(user, obj)
        return {"permission": level_name(level), "sources": await self._sources(hits)}

    async def open_check_batch(
        self, app: App, *, data_code: str, data_ids: Sequence[str], user: User
    ) -> dict[str, str]:
        """用户对每条数据的有效级别（含编码级授权）→ {data_id: 级别}。"""
        dt = await self._type_of_app(app, data_code)
        objects = await self._objects(dt, data_ids)
        levels = await self.levels_of(user, list(objects.values()))
        # 还没登记成数据对象的（如登记前的存量）：编码级授权照样覆盖它
        type_level, _ = await self.type_level_of(user, dt.uuid)
        return {
            i: level_name(levels[objects[i].uuid][0] if i in objects else type_level)
            for i in data_ids
        }

    async def open_accessible_batch(
        self, app: App, *, data_codes: Sequence[str], users: Sequence[User], min_level: Any
    ) -> dict[UUID, dict[str, dict[str, Any]]]:
        """每个用户在每个编码上：授给单条数据的（≥ min），和编码级授权的级别。

        → {用户: {编码: {items: {data_id: 级别}, type_permission}}}
        ★ 编码级授权不展开成一条条数据（那是「全部」，可能很多）：type_permission ≥ min 就是全部都能
          访问。要展开、要分页的用 open_accessible。
        """
        found = await self._types_of_app(app, data_codes)
        if len(found) != len(set(data_codes)):
            raise NotFound("DATA_TYPE_NOT_FOUND", "数据编码不存在")
        types = {t.uuid: c for c, t in found.items()}
        lv = _parse_level(min_level or "READ")
        out: dict[UUID, dict[str, dict[str, Any]]] = {
            u.uuid: {c: {"items": {}, "type_permission": "NONE"} for c in types.values()}
            for u in users
        }
        able = [u for u in users if u.status != Status.DISABLED]
        own = await match_users(
            self.session,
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
                out[uid][code]["items"][data_id] = level_name(level)
        for (uid, type_uuid), hits in (await self._type_hits(users, types)).items():
            out[uid][types[type_uuid]]["type_permission"] = level_name(_max_level(hits))
        return out

    async def open_accessible(
        self,
        app: App,
        *,
        data_code: str,
        user: User,
        min_level: Any,
        page: Page,
        include_type: bool = True,
    ) -> dict[str, Any]:
        """可访问的数据：有效级别（含编码级授权）≥ min。

        type_permission：编码级授权给的级别。≥ min 时该编码下全部数据都可访问 —— 应用里
        还没登记成数据对象的那些（如登记前的存量）也应按它放行。

        include_type=False：只看授给单条数据的 —— 应用要的是「成员」而不是「能访问」时用
        （如按团队成员同步代码仓协作者：管全部团队的人不是每个团队的成员）。
        """
        dt = await self._type_of_app(app, data_code)
        lv = _parse_level(min_level or "READ")
        if user.status == Status.DISABLED:
            return {"items": [], "total": 0, "type_permission": "NONE"}
        type_level, _ = await self.type_level_of(user, dt.uuid)
        effective_type = type_level if include_type else 0
        own = (
            select(DataAcl.data_object_uuid.label("obj"), func.max(DataAcl.level).label("level"))
            .where(await self._user_filter(user))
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
            "total": total,
            "items": [{"data_id": d, "permission": level_name(lvl)} for d, lvl in rows],
            "type_permission": level_name(type_level),
        }

    async def open_type_level(self, app: App, *, data_code: str, user: User) -> dict[str, Any]:
        """用户对某编码下全部数据的级别（编码级授权）。应用据此判断「能不能看 / 管全部」。"""
        dt = await self._type_of_app(app, data_code)
        level, hits = await self.type_level_of(user, dt.uuid)
        return {"permission": level_name(level), "sources": await self._sources(hits)}

    async def open_type_levels(
        self, app: App, *, data_codes: Sequence[str], user: User
    ) -> dict[str, str]:
        """用户在多个编码上的编码级授权 → {编码: 级别}。

        还没登记的编码回 NONE（没登记就不可能有授权）：调用方刚加了新编码、目录还没同步过来时，
        不该让它的整个授权快照失败。登记在别的应用名下的照样拒绝。
        """
        types = await self._types_of_app(app, data_codes)
        hits = await self._type_hits([user], [t.uuid for t in types.values()])
        return {
            c: level_name(_max_level(hits.get((user.uuid, types[c].uuid), ())))
            if c in types
            else "NONE"
            for c in data_codes
        }

    # ───────────────────────────── 数据编码级授权（管理台）

    async def _type_or_404(self, dt_uuid: UUID) -> DataType:
        dt = (
            await self.session.execute(select(DataType).where(DataType.uuid == dt_uuid))
        ).scalar_one_or_none()
        if dt is None:
            raise NotFound("DATA_TYPE_NOT_FOUND", "数据编码不存在")
        return dt

    async def _require_type_manager(self, me: User, dt: DataType, can_grant: bool) -> None:
        """改编码级授权：用户中心的 data:type_grant，或该编码的编码级 Owner。"""
        if can_grant or (await self.type_level_of(me, dt.uuid))[0] >= 3:
            return
        raise Forbidden("NOT_DATA_TYPE_OWNER", "只有该编码的 Owner 或权限管理员可以修改")

    async def type_acl(
        self, me: User, dt_uuid: UUID, *, can_view_all: bool, can_grant: bool
    ) -> dict[str, Any]:
        dt = await self._type_or_404(dt_uuid)
        my_level, hits = await self.type_level_of(me, dt.uuid)
        if not (can_view_all or can_grant or my_level):
            raise Forbidden("PERMISSION_DENIED", "没有该编码的权限")
        rows = list(
            await self.session.scalars(
                select(DataTypeAcl)
                .where(DataTypeAcl.data_type_uuid == dt.uuid)
                .order_by(DataTypeAcl.level.desc(), DataTypeAcl.id)
            )
        )
        app = (await self.session.execute(select(App).where(App.uuid == dt.app_uuid))).scalar_one()
        return {
            "data_type": {"id": str(dt.uuid), "code": dt.code, "name": dt.name, "app": app.name},
            "my_level": level_name(my_level),
            "my_sources": await self._sources(hits),
            "can_manage": can_grant or my_level >= 3,
            "acl": await self._acl_view(rows),
        }

    async def type_acls(self, me: User, *, can_view_all: bool) -> dict[str, list[dict[str, Any]]]:
        """各编码的编码级授权 → {编码 id: 授权}：「整类授权」表一次取齐，不逐个编码问。

        只含有授权的编码；没有 data:view 的人只看得到自己有级别的编码。
        """
        stmt = select(DataTypeAcl).order_by(DataTypeAcl.level.desc(), DataTypeAcl.id)
        if not can_view_all:
            mine = await match_users(self.session, DataTypeAcl, [me])
            stmt = stmt.where(
                DataTypeAcl.data_type_uuid.in_({a.data_type_uuid for a in mine[me.uuid]})
            )
        rows = list(await self.session.scalars(stmt))
        out: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for row, view in zip(rows, await self._acl_view(rows), strict=True):
            out[str(row.data_type_uuid)].append(view)
        return out

    async def add_type_acl(
        self,
        me: User,
        dt_uuid: UUID,
        level: Any,
        subjects: list[tuple[str, UUID]],
        include_sub: bool,
        *,
        can_grant: bool,
    ) -> dict[str, int]:
        dt = await self._type_or_404(dt_uuid)
        await self._require_type_manager(me, dt, can_grant)
        lv = _parse_level(level)
        names = await self._subjects(subjects)
        user_ids = [sid for st, sid in subjects if st == "user"]
        if user_ids and await self.session.scalar(
            select(User.uuid)
            .where(User.uuid.in_(user_ids), User.user_type == UserType.DIGITAL)
            .limit(1)
        ):
            raise Invalid("DIGITAL_NOT_ALLOWED", "全部数据授权不能授给数字员工，请按单条数据共享")
        existing = {
            a.user_uuid or a.dept_uuid: a
            for a in await self.session.scalars(
                select(DataTypeAcl).where(
                    DataTypeAcl.data_type_uuid == dt.uuid, _on_subjects(DataTypeAcl, subjects)
                )
            )
        }
        added = updated = 0
        for st, sid in dict.fromkeys(subjects):
            sub = include_sub if st == "dept" else False
            acl = existing.get(sid)
            if acl is not None:
                acl.level = lv
                acl.include_sub = sub
                acl.granted_by = self.actor.user_uuid
                updated += 1
                continue
            self.session.add(
                DataTypeAcl(
                    data_type_uuid=dt.uuid,
                    level=lv,
                    subject_type=st,
                    user_uuid=sid if st == "user" else None,
                    dept_uuid=sid if st == "dept" else None,
                    include_sub=sub,
                    granted_by=self.actor.user_uuid,
                )
            )
            added += 1
        await self.session.flush()
        record(
            self.session,
            self.actor,
            "data_type_acl.add",
            "data_type",
            dt.uuid,
            f"{dt.code} · 全部",
            level=_LABELS[lv],
            subjects=names,
        )
        return {"added": added, "updated": updated}

    async def _type_acl_row(self, acl_uuid: UUID) -> DataTypeAcl:
        a = (
            await self.session.execute(select(DataTypeAcl).where(DataTypeAcl.uuid == acl_uuid))
        ).scalar_one_or_none()
        if a is None:
            raise NotFound("DATA_TYPE_ACL_NOT_FOUND", "数据编码授权不存在")
        return a

    async def update_type_acl(
        self,
        me: User,
        acl_uuid: UUID,
        *,
        level: Any = None,
        include_sub: bool | None = None,
        can_grant: bool,
    ) -> None:
        a = await self._type_acl_row(acl_uuid)
        dt = await self._type_or_404(a.data_type_uuid)
        await self._require_type_manager(me, dt, can_grant)
        changes: dict[str, Any] = {}
        if level is not None:
            lv = _parse_level(level)
            if lv != a.level:
                changes["level"] = [_LABELS[a.level], _LABELS[lv]]
                a.level = lv
        if (
            include_sub is not None
            and a.subject_type == SubjectType.DEPT
            and include_sub != a.include_sub
        ):
            changes["include_sub"] = include_sub
            a.include_sub = include_sub
        a.granted_by = me.uuid
        await self.session.flush()
        if changes:
            record(
                self.session,
                self.actor,
                "data_type_acl.update",
                "data_type",
                dt.uuid,
                f"{dt.code} · 全部",
                changes=changes,
            )

    async def delete_type_acl(self, me: User, acl_uuid: UUID, *, can_grant: bool) -> None:
        a = await self._type_acl_row(acl_uuid)
        dt = await self._type_or_404(a.data_type_uuid)
        await self._require_type_manager(me, dt, can_grant)
        await self.session.delete(a)
        await self.session.flush()
        record(
            self.session,
            self.actor,
            "data_type_acl.delete",
            "data_type",
            dt.uuid,
            f"{dt.code} · 全部",
        )

    async def open_delete(self, app: App, *, data_code: str, data_id: str) -> dict[str, int]:
        return await self.open_delete_batch(app, data_code=data_code, data_ids=[data_id])

    async def open_delete_batch(
        self, app: App, *, data_code: str, data_ids: Sequence[str]
    ) -> dict[str, int]:
        """应用里的数据删了：清掉这些数据和它们的全部授权。没登记过的跳过。"""
        dt = await self._type_of_app(app, data_code)
        objects = list((await self._objects(dt, data_ids)).values())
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
        labels = await self._obj_labels(objects)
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
