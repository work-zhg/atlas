from __future__ import annotations

import builtins
from collections import defaultdict
from collections.abc import Iterable, Sequence
from typing import Any, NotRequired, TypedDict
from uuid import UUID

from atlas_base import iso, localize
from sqlalchemy import Select, and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..catalog.builtin import uc_app_uuid
from ..common import GrantedOut, Page
from ..db.models import App, Dept, Grant, Position, PositionRole, Role, User
from ..directory.subjects import SubjectResolver, path_uuids
from ..errors import Invalid, NotFound
from ..i18n import t
from ..kernel.audit import Actor, record
from ..states import GrantKind, Status, SubjectType
from .effective import EffectivePermissions, dept_source
from .super_admin import SuperAdminGuard

__all__ = ["GrantService"]


def _on_depts(grants: Sequence[Grant]) -> bool:
    return any(g.dept_uuid is not None for g in grants)


class GrantTarget(TypedDict):
    """授的是什么：角色（带所属应用）或岗位。"""

    id: str
    name: str
    code: str
    app: NotRequired[str | None]


class GrantSubject(TypedDict):
    type: SubjectType
    id: str
    name: str
    account: NotRequired[str]
    status: NotRequired[Status]
    path: NotRequired[list[str]]


class GrantOut(TypedDict):
    """一条角色授权、岗位授权。"""

    id: str
    kind: GrantKind
    target: GrantTarget
    subject: GrantSubject
    include_sub: bool
    covered: int
    granted_by: str | None
    granted_at: str


class RoleHolderUser(TypedDict):
    id: str
    name: str
    account: str
    status: Status


class RoleHolderOut(TypedDict):
    user: RoleHolderUser
    dept: str
    sources: list[str]


class GrantPageOut(TypedDict):
    total: int
    items: list[GrantOut]


class SubjectGrantsOut(TypedDict):
    own: list[GrantOut]
    inherited: list[GrantOut]


class GrantRevokedOut(TypedDict):
    covered: int


class RolePositionOut(TypedDict):
    id: str
    name: str
    grants: list[GrantOut]


class RoleGrantsOut(TypedDict):
    grants: list[GrantOut]
    positions: list[RolePositionOut]


class RoleHolderPageOut(TypedDict):
    items: list[RoleHolderOut]
    total: int


def _grants() -> Select[tuple[Grant]]:
    return select(Grant).where(
        or_(Grant.role_uuid.is_(None), Grant.role_uuid.in_(select(Role.uuid)))
    )


class GrantService:
    def __init__(self, session: AsyncSession, actor: Actor) -> None:
        self.session = session
        self.actor = actor
        self.guard = SuperAdminGuard(session, actor)
        self.subjects = SubjectResolver(session)

    async def get(self, uuid: UUID) -> Grant:
        g = (await self.session.execute(_grants().where(Grant.uuid == uuid))).scalar_one_or_none()
        if g is None:
            raise NotFound("GRANT_NOT_FOUND", t("grant.notFound"))
        return g

    async def describe(self, grants: list[Grant]) -> list[GrantOut]:
        role_ids = {g.role_uuid for g in grants if g.role_uuid}
        pos_ids = {g.position_uuid for g in grants if g.position_uuid}
        user_ids = {g.user_uuid for g in grants if g.user_uuid}
        roles = (
            {
                r.uuid: r
                for r in await self.session.scalars(select(Role).where(Role.uuid.in_(role_ids)))
            }
            if role_ids
            else {}
        )
        apps = {a.uuid: a.said("name") for a in await self.session.scalars(select(App))}
        positions = (
            {
                p.uuid: p
                for p in await self.session.scalars(
                    select(Position).where(Position.uuid.in_(pos_ids))
                )
            }
            if pos_ids
            else {}
        )
        users = (
            {
                u.uuid: u
                for u in await self.session.scalars(select(User).where(User.uuid.in_(user_ids)))
            }
            if user_ids
            else {}
        )
        depts = {d.uuid: d for d in await self.session.scalars(select(Dept))}
        exact, with_sub = await self._member_counts(depts) if _on_depts(grants) else ({}, {})
        actors = {
            u.uuid: u.name
            for u in await self.session.scalars(
                select(User).where(User.uuid.in_({g.granted_by for g in grants if g.granted_by}))
            )
        }
        out: list[GrantOut] = []
        for g in grants:
            target: GrantTarget
            subject: GrantSubject
            if g.kind == GrantKind.ROLE:
                r = roles[g.role_uuid]  # type: ignore[index]
                target = {
                    "id": str(r.uuid),
                    "name": r.said("name"),
                    "code": r.code,
                    "app": apps.get(r.app_uuid),
                }
            else:
                p = positions[g.position_uuid]  # type: ignore[index]
                target = {"id": str(p.uuid), "name": p.name, "code": p.code}
            if g.subject_type == SubjectType.USER:
                u = users[g.user_uuid]  # type: ignore[index]
                subject = {
                    "type": SubjectType.USER,
                    "id": str(u.uuid),
                    "name": u.name,
                    "account": u.account,
                    "status": Status(u.status),
                }
                covered = 1
            else:
                d = depts[g.dept_uuid]  # type: ignore[index]
                names = [depts[x].name for x in path_uuids(d.path) if x in depts]
                subject = {
                    "type": SubjectType.DEPT,
                    "id": str(d.uuid),
                    "name": d.name,
                    "path": names,
                }
                covered = (with_sub if g.include_sub else exact).get(d.uuid, 0)
            out.append(
                {
                    "id": str(g.uuid),
                    "kind": GrantKind(g.kind),
                    "target": target,
                    "subject": subject,
                    "include_sub": g.include_sub,
                    "covered": covered,
                    "granted_by": actors.get(g.granted_by) if g.granted_by else None,
                    "granted_at": iso(g.granted_at),
                }
            )
        return out

    async def _member_counts(
        self, depts: dict[UUID, Dept]
    ) -> tuple[dict[UUID, int], dict[UUID, int]]:
        rows = await self.session.execute(
            select(User.dept_uuid, func.count())
            .where(User.dept_uuid.is_not(None))
            .group_by(User.dept_uuid)
        )
        exact = {d: int(n) for d, n in rows}
        with_sub: dict[UUID, int] = defaultdict(int)
        for dept_uuid, n in exact.items():
            for x in path_uuids(depts[dept_uuid].path):
                with_sub[x] += n
        return exact, with_sub

    async def list(
        self, *, kind: str | None, subject_type: str | None, q: str | None, page: Page
    ) -> GrantPageOut:
        stmt = _grants()
        if kind in GrantKind:
            stmt = stmt.where(Grant.kind == kind)
        if subject_type in SubjectType:
            stmt = stmt.where(Grant.subject_type == subject_type)
        if q:
            like = f"%{q.strip()}%"
            stmt = stmt.where(
                or_(
                    Grant.role_uuid.in_(select(Role.uuid).where(Role.name.like(like))),
                    Grant.position_uuid.in_(select(Position.uuid).where(Position.name.like(like))),
                    Grant.user_uuid.in_(
                        select(User.uuid).where(or_(User.name.like(like), User.account.like(like)))
                    ),
                    Grant.dept_uuid.in_(select(Dept.uuid).where(Dept.name.like(like))),
                )
            )
        total = await self.session.scalar(select(func.count()).select_from(stmt.subquery()))
        rows = list(
            await self.session.scalars(
                stmt.order_by(Grant.granted_at.desc(), Grant.id.desc())
                .offset(page.offset)
                .limit(page.limit)
            )
        )
        return {"total": total or 0, "items": await self.describe(rows)}

    async def of_subject(self, subject_type: str, uuid: UUID) -> SubjectGrantsOut:
        if subject_type == SubjectType.USER:
            user = (
                await self.session.execute(select(User).where(User.uuid == uuid))
            ).scalar_one_or_none()
            if user is None:
                raise NotFound("USER_NOT_FOUND", t("user.notFound"))
            own = list(await self.session.scalars(_grants().where(Grant.user_uuid == uuid)))
            inherited = []
            if user.dept_uuid is not None:
                chain = await self.subjects.chain(user.dept_uuid)
                anc = chain[:-1]
                cond = [Grant.dept_uuid == user.dept_uuid]
                if anc:
                    cond.append(and_(Grant.include_sub.is_(True), Grant.dept_uuid.in_(anc)))
                inherited = list(await self.session.scalars(_grants().where(or_(*cond))))
        elif subject_type == SubjectType.DEPT:
            dept = (
                await self.session.execute(select(Dept).where(Dept.uuid == uuid))
            ).scalar_one_or_none()
            if dept is None:
                raise NotFound("DEPT_NOT_FOUND", t("dept.notFound"))
            own = list(await self.session.scalars(_grants().where(Grant.dept_uuid == uuid)))
            anc = path_uuids(dept.path)[:-1]
            inherited = (
                list(
                    await self.session.scalars(
                        _grants().where(Grant.include_sub.is_(True), Grant.dept_uuid.in_(anc))
                    )
                )
                if anc
                else []
            )
        else:
            raise Invalid("VALIDATION_FAILED", t("grant.subjectTypeInvalid"))
        rows = await self.describe([*own, *inherited])
        return {"own": rows[: len(own)], "inherited": rows[len(own) :]}

    async def _check_subjects(
        self, kind: str, targets: Sequence[Any], subjects: Sequence[tuple[str, UUID]]
    ) -> builtins.list[str]:
        if any(st not in SubjectType for st, _ in subjects):
            raise Invalid("VALIDATION_FAILED", t("grant.subjectTypeInvalid"))
        user_ids = {sid for st, sid in subjects if st == SubjectType.USER}
        dept_ids = {sid for st, sid in subjects if st == SubjectType.DEPT}
        users = (
            {
                u.uuid: u
                for u in await self.session.scalars(select(User).where(User.uuid.in_(user_ids)))
            }
            if user_ids
            else {}
        )
        depts: dict[UUID, str] = {}
        if dept_ids:
            rows = await self.session.execute(
                select(Dept.uuid, Dept.name).where(Dept.uuid.in_(dept_ids))
            )
            depts = dict(rows.tuples().all())
        if len(users) != len(user_ids):
            raise Invalid("SUBJECT_NOT_FOUND", t("user.notFound"))
        if len(depts) != len(dept_ids):
            raise Invalid("SUBJECT_NOT_FOUND", t("dept.notFound"))
        disabled = [u.name for u in users.values() if u.status == Status.DISABLED]
        if disabled:
            raise Invalid("USER_DISABLED", t("grant.usersDisabled", disabled=list(disabled)))
        digital = [u.name for u in users.values() if u.is_digital]
        if digital:
            await self._check_digital_targets(kind, targets, digital)
        return [users[i].name if st == SubjectType.USER else depts[i] for st, i in subjects]

    async def _check_digital_targets(
        self, kind: str, targets: Sequence[Any], digital: builtins.list[str]
    ) -> None:
        uc_app = await uc_app_uuid(self.session)
        if kind == GrantKind.ROLE:
            hit = any(t.app_uuid == uc_app for t in targets)
        else:
            hit = (
                await self.session.scalar(
                    select(Role.uuid)
                    .join(PositionRole, PositionRole.role_uuid == Role.uuid)
                    .where(
                        PositionRole.position_uuid.in_([t.uuid for t in targets]),
                        Role.app_uuid == uc_app,
                    )
                    .limit(1)
                )
                is not None
            )
        if hit:
            raise Invalid(
                "DIGITAL_NOT_ALLOWED",
                t("grant.notForDigital", digital=list(digital)),
            )

    async def add(
        self,
        kind: str,
        target_uuids: builtins.list[UUID],
        subjects: builtins.list[tuple[str, UUID]],
        include_sub: bool,
    ) -> GrantedOut:
        if kind not in ("role", "position"):
            raise Invalid("VALIDATION_FAILED", t("grant.targetTypeInvalid"))
        if not target_uuids or not subjects:
            raise Invalid("VALIDATION_FAILED", t("grant.chooseBoth"))
        rows: Iterable[Role | Position] = (
            await self.session.scalars(select(Role).where(Role.uuid.in_(target_uuids)))
            if kind == GrantKind.ROLE
            else await self.session.scalars(select(Position).where(Position.uuid.in_(target_uuids)))
        )
        targets = {t.uuid: t for t in rows}
        if len(targets) != len(set(target_uuids)):
            raise Invalid("TARGET_NOT_FOUND", t("grant.targetNotFound"))
        names = await self._check_subjects(kind, list(targets.values()), subjects)
        added = updated = 0
        col = Grant.role_uuid if kind == GrantKind.ROLE else Grant.position_uuid
        async with self.guard.protect():
            existing = {
                (g.role_uuid or g.position_uuid, g.user_uuid or g.dept_uuid): g
                for g in await self.session.scalars(
                    select(Grant).where(
                        Grant.kind == kind,
                        col.in_(list(targets)),
                        or_(
                            Grant.user_uuid.in_({sid for st, sid in subjects if st == "user"}),
                            Grant.dept_uuid.in_({sid for st, sid in subjects if st == "dept"}),
                        ),
                    )
                )
            }
            for tid in targets:
                for st, sid in dict.fromkeys(subjects):
                    ex = existing.get((tid, sid))
                    if ex is not None:
                        if st == "dept" and ex.include_sub != include_sub:
                            ex.include_sub = include_sub
                            updated += 1
                        continue
                    self.session.add(
                        Grant(
                            kind=kind,
                            role_uuid=tid if kind == GrantKind.ROLE else None,
                            position_uuid=tid if kind == GrantKind.POSITION else None,
                            subject_type=st,
                            user_uuid=sid if st == "user" else None,
                            dept_uuid=sid if st == "dept" else None,
                            include_sub=include_sub if st == "dept" else False,
                            granted_by=self.actor.user_uuid,
                        )
                    )
                    added += 1
        if added or updated:
            record(
                self.session,
                self.actor,
                f"grant.add_{kind}",
                kind,
                None,
                "、".join(t.name for t in targets.values()),
                subjects=names,
                include_sub=include_sub,
                added=added,
                updated=updated,
            )
        return {"added": added, "updated": updated}

    def grant_role(self, role_uuid: UUID, role_name: str, user: User, **detail: Any) -> None:
        self.session.add(
            Grant(
                kind=GrantKind.ROLE,
                role_uuid=role_uuid,
                subject_type=SubjectType.USER,
                user_uuid=user.uuid,
                tenant_uuid=user.tenant_uuid,
            )
        )
        record(
            self.session,
            self.actor,
            "grant.add_role",
            "role",
            role_uuid,
            role_name,
            tenant_uuid=user.tenant_uuid,
            subjects=[user.name],
            **detail,
        )

    async def direct_roles(self, user_uuid: UUID, role_uuids: Sequence[UUID]) -> set[UUID]:
        return set(
            await self.session.scalars(
                select(Grant.role_uuid).where(
                    Grant.kind == GrantKind.ROLE,
                    Grant.role_uuid.in_(role_uuids),
                    Grant.user_uuid == user_uuid,
                )
            )
        )

    async def direct_holders(self, role_uuid: UUID, user_uuids: Sequence[UUID]) -> set[UUID]:
        return set(
            await self.session.scalars(
                select(Grant.user_uuid).where(
                    Grant.kind == GrantKind.ROLE,
                    Grant.role_uuid == role_uuid,
                    Grant.user_uuid.in_(user_uuids),
                )
            )
        )

    async def set_include_sub(self, uuid: UUID, include_sub: bool) -> Grant:
        g = await self.get(uuid)
        if g.subject_type != SubjectType.DEPT:
            raise Invalid("VALIDATION_FAILED", t("grant.onlyDeptWithSub"))
        async with self.guard.protect():
            g.include_sub = include_sub
        record(
            self.session, self.actor, "grant.scope", "grant", g.uuid, None, include_sub=include_sub
        )
        return g

    async def revoke(self, uuid: UUID, *, dry_run: bool = False) -> GrantRevokedOut:
        g = await self.get(uuid)
        info = (await self.describe([g]))[0]
        if dry_run:
            return {"covered": info["covered"]}
        async with self.guard.protect():
            await self.session.delete(g)
        record(
            self.session,
            self.actor,
            "grant.revoke",
            "grant",
            g.uuid,
            f"{info['target']['name']} → {info['subject']['name']}",
            covered=info["covered"],
        )
        return {"covered": info["covered"]}

    async def role_grants(self, role_uuid: UUID) -> RoleGrantsOut:
        grants = list(await self.session.scalars(_grants().where(Grant.role_uuid == role_uuid)))
        positions = list(
            await self.session.scalars(
                select(Position)
                .join(PositionRole, PositionRole.position_uuid == Position.uuid)
                .where(PositionRole.role_uuid == role_uuid)
            )
        )
        by_position = await self.of_positions([p.uuid for p in positions])
        rows = [*grants, *(g for p in positions for g in by_position[p.uuid])]
        views = iter(await self.describe(rows))
        return {
            "grants": [next(views) for _ in grants],
            "positions": [
                {
                    "id": str(p.uuid),
                    "name": p.name,
                    "grants": [next(views) for _ in by_position[p.uuid]],
                }
                for p in positions
            ],
        }

    async def of_positions(
        self, position_uuids: builtins.list[UUID]
    ) -> dict[UUID, builtins.list[Grant]]:
        out: dict[UUID, list[Grant]] = {p: [] for p in position_uuids}
        if position_uuids:
            for g in await self.session.scalars(
                select(Grant).where(Grant.position_uuid.in_(position_uuids)).order_by(Grant.id)
            ):
                out[g.position_uuid].append(g)  # type: ignore[index]
        return out

    async def holders(self, role_uuid: UUID, page: Page) -> RoleHolderPageOut:
        mapping = (await EffectivePermissions(self.session).holders([role_uuid]))[role_uuid]
        users = list(
            await self.session.scalars(
                select(User)
                .where(User.uuid.in_(list(mapping)))
                .order_by(User.account)
                .offset(page.offset)
                .limit(page.limit)
            )
            if mapping
            else ()
        )
        depts = {d.uuid: d for d in await self.session.scalars(select(Dept))}
        positions = {p.uuid: p.name for p in await self.session.scalars(select(Position))}
        out: list[RoleHolderOut] = []
        for u in users:
            sources: list[str] = []
            for g in mapping[u.uuid]:
                if g.position_uuid is not None:
                    sources.append(
                        localize(t("source.position", name=positions.get(g.position_uuid) or ""))
                    )
                elif g.dept_uuid is not None:
                    sources.append(localize(dept_source(depts[g.dept_uuid].name, g.include_sub)))
                else:
                    sources.append(localize(t("source.direct")))
            out.append(
                {
                    "user": {
                        "id": str(u.uuid),
                        "name": u.name,
                        "account": u.account,
                        "status": Status(u.status),
                    },
                    "dept": depts[u.dept_uuid].name if u.dept_uuid else localize(t("digital.name")),
                    "sources": sorted(set(sources)),
                }
            )
        return {"items": out, "total": len(mapping)}
