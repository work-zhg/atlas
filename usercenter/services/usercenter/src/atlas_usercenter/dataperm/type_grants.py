from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from typing import Any, TypedDict
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..common import GrantedOut
from ..db.models import App, DataType, DataTypeAcl, User
from ..directory.subjects import SubjectResolver
from ..errors import Forbidden, Invalid, NotFound
from ..i18n import t
from ..kernel.audit import Actor, record
from ..states import SubjectType, UserType
from .authority import GrantAuthority
from .level import Level, LevelName, level_name
from .levels import Levels
from .subjects import Subject, check_subjects, on_subjects
from .views import AclOut, GrantSourceOut, acl_views, sources

__all__ = ["TypeGrants"]


class DataTypeRef(TypedDict):
    id: str
    code: str
    name: str
    app: str


class TypeGrantsOut(TypedDict):
    data_type: DataTypeRef
    my_level: LevelName
    my_sources: list[GrantSourceOut]
    can_manage: bool
    acl: list[AclOut]


class TypeGrants:
    def __init__(self, session: AsyncSession, actor: Actor) -> None:
        self.session = session
        self.actor = actor
        self.subjects = SubjectResolver(session)
        self.levels = Levels(session)

    async def _type(self, dt_uuid: UUID) -> DataType:
        dt = (
            await self.session.execute(select(DataType).where(DataType.uuid == dt_uuid))
        ).scalar_one_or_none()
        if dt is None:
            raise NotFound("DATA_TYPE_NOT_FOUND", t("dataType.notFound"))
        return dt

    async def _require_manager(self, by: GrantAuthority, dt: DataType) -> None:
        if by.can_grant_types:
            return
        if by.person and (await self.levels.of_type(by.person, dt.uuid))[0] >= Level.OWNER:
            return
        raise Forbidden("NOT_DATA_TYPE_OWNER", t("dataType.ownerOnly"))

    async def of_type(
        self, by: GrantAuthority, dt_uuid: UUID, *, can_view_all: bool
    ) -> TypeGrantsOut:
        dt = await self._type(dt_uuid)
        my_level, hits = await self.levels.of_type(by.person, dt.uuid) if by.person else (0, [])
        if not (can_view_all or by.can_grant_types or my_level):
            raise Forbidden("PERMISSION_DENIED", t("dataType.noPermission"))
        rows = list(
            await self.session.scalars(
                select(DataTypeAcl)
                .where(DataTypeAcl.data_type_uuid == dt.uuid)
                .order_by(DataTypeAcl.level.desc(), DataTypeAcl.id)
            )
        )
        app = (await self.session.execute(select(App).where(App.uuid == dt.app_uuid))).scalar_one()
        return {
            "data_type": {
                "id": str(dt.uuid),
                "code": dt.code,
                "name": dt.said("name"),
                "app": app.said("name"),
            },
            "my_level": level_name(my_level),
            "my_sources": await sources(self.session, hits),
            "can_manage": by.can_grant_types or my_level >= Level.OWNER,
            "acl": await acl_views(self.session, rows),
        }

    async def all(self, me: User, *, can_view_all: bool) -> dict[str, list[AclOut]]:
        stmt = select(DataTypeAcl).order_by(DataTypeAcl.level.desc(), DataTypeAcl.id)
        if not can_view_all:
            mine = await self.subjects.match(DataTypeAcl, [me])
            stmt = stmt.where(
                DataTypeAcl.data_type_uuid.in_({a.data_type_uuid for a in mine[me.uuid]})
            )
        rows = list(await self.session.scalars(stmt))
        out: dict[str, list[AclOut]] = defaultdict(list)
        for row, view in zip(rows, await acl_views(self.session, rows), strict=True):
            out[str(row.data_type_uuid)].append(view)
        return out

    async def add(
        self,
        by: GrantAuthority,
        dt_uuid: UUID,
        level: Any,
        subjects: Sequence[Subject],
        include_sub: bool,
    ) -> GrantedOut:
        dt = await self._type(dt_uuid)
        await self._require_manager(by, dt)
        lv = Level.parse(level)
        names = await check_subjects(self.session, subjects)
        user_ids = [sid for st, sid in subjects if st == "user"]
        if user_ids and await self.session.scalar(
            select(User.uuid)
            .where(User.uuid.in_(user_ids), User.user_type == UserType.DIGITAL)
            .limit(1)
        ):
            raise Invalid("DIGITAL_NOT_ALLOWED", t("dataType.notForDigital"))
        existing = {
            a.user_uuid or a.dept_uuid: a
            for a in await self.session.scalars(
                select(DataTypeAcl).where(
                    DataTypeAcl.data_type_uuid == dt.uuid, on_subjects(DataTypeAcl, subjects)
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
            level=lv.label,
            subjects=names,
        )
        return {"added": added, "updated": updated}

    async def _row(self, acl_uuid: UUID) -> DataTypeAcl:
        a = (
            await self.session.execute(select(DataTypeAcl).where(DataTypeAcl.uuid == acl_uuid))
        ).scalar_one_or_none()
        if a is None:
            raise NotFound("DATA_TYPE_ACL_NOT_FOUND", t("dataType.grantNotFound"))
        return a

    async def change(
        self,
        by: GrantAuthority,
        acl_uuid: UUID,
        *,
        level: Any = None,
        include_sub: bool | None = None,
    ) -> None:
        a = await self._row(acl_uuid)
        dt = await self._type(a.data_type_uuid)
        await self._require_manager(by, dt)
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
        a.granted_by = by.person.uuid if by.person else None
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

    async def remove(self, by: GrantAuthority, acl_uuid: UUID) -> None:
        a = await self._row(acl_uuid)
        dt = await self._type(a.data_type_uuid)
        await self._require_manager(by, dt)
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
