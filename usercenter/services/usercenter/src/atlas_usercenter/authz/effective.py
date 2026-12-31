from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from typing import Any, TypedDict
from uuid import UUID

from atlas_base import Text
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..catalog.enablement import AppEnablement
from ..catalog.menus import MenuNode, visible_menus
from ..catalog.roles import RoleService
from ..db.models import App, Dept, Grant, Position, PositionRole, Role, User
from ..directory.subjects import SubjectResolver, path_uuids
from ..i18n import t
from ..kernel.audit import Actor
from ..states import GrantKind, Status, SubjectType

__all__ = ["AuthzSnapshot", "EffectivePermissions", "EffectiveRole", "RoleSource"]


def dept_source(name: str, include_sub: bool) -> Text:
    if include_sub:
        return t("source.deptWithSub", name=name)
    return t("source.dept", name=name)


@dataclass
class RoleSource:
    kind: str
    label: str
    grant_uuid: UUID


@dataclass
class EffectiveRole:
    role: Role
    sources: list[RoleSource] = field(default_factory=list)


class AuthzOut(TypedDict):
    can_access: bool
    roles: list[str]
    permissions: list[str]
    menus: list[MenuNode]


@dataclass(frozen=True)
class AuthzSnapshot:
    can_access: bool = False
    roles: list[str] = field(default_factory=list)
    permissions: list[str] = field(default_factory=list)
    menus: list[MenuNode] = field(default_factory=list)

    @classmethod
    def denied(cls) -> AuthzSnapshot:
        return cls()

    def to_dict(self) -> AuthzOut:
        return {
            "can_access": self.can_access,
            "roles": self.roles,
            "permissions": self.permissions,
            "menus": self.menus,
        }


@dataclass
class _Loaded:
    hits: dict[UUID, list[Grant]]
    dept_names: dict[UUID, str]
    positions: dict[UUID, Position]
    position_roles: dict[UUID, list[UUID]]
    roles: dict[UUID, Role]


class RoleUsageNumbers(TypedDict):
    """删应用内置角色的影响面：各企业一共几条授权、几个岗位。"""

    grants: int
    positions: int


class RoleUsageOut(TypedDict):
    grants: int
    positions: list[str]
    holders: int


def _granting(role_uuids: list[UUID], positions: Iterable[UUID]) -> Any:
    held = Grant.role_uuid.in_(role_uuids)
    through = list(positions)
    return or_(held, Grant.position_uuid.in_(through)) if through else held


class EffectivePermissions:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.subjects = SubjectResolver(session)

    async def _load(self, users: Sequence[User]) -> _Loaded:
        hits = await self.subjects.match(Grant, users)
        grants = [g for rows in hits.values() for g in rows]
        dept_ids = {g.dept_uuid for g in grants if g.dept_uuid is not None}
        pos_ids = {g.position_uuid for g in grants if g.position_uuid is not None}
        role_ids = {g.role_uuid for g in grants if g.role_uuid is not None}
        out = _Loaded(hits, {}, {}, defaultdict(list), {})
        if dept_ids:
            rows = await self.session.execute(
                select(Dept.uuid, Dept.name).where(Dept.uuid.in_(dept_ids))
            )
            out.dept_names = dict(rows.tuples().all())
        if pos_ids:
            links = await self.session.execute(
                select(Position, PositionRole.role_uuid)
                .outerjoin(PositionRole, PositionRole.position_uuid == Position.uuid)
                .where(Position.uuid.in_(pos_ids))
                .order_by(PositionRole.id)
            )
            for p, rid in links:
                out.positions[p.uuid] = p
                if rid is not None:
                    out.position_roles[p.uuid].append(rid)
                    role_ids.add(rid)
        if role_ids:
            out.roles = {
                r.uuid: r
                for r in await self.session.scalars(select(Role).where(Role.uuid.in_(role_ids)))
            }
        return out

    @staticmethod
    def _roles(user: User, loaded: _Loaded) -> dict[UUID, EffectiveRole]:
        if user.status == Status.DISABLED:
            return {}
        out: dict[UUID, EffectiveRole] = {}

        def add(role_uuid: UUID, source: RoleSource) -> None:
            if role_uuid not in loaded.roles:
                return
            out.setdefault(role_uuid, EffectiveRole(loaded.roles[role_uuid])).sources.append(source)

        for g in loaded.hits[user.uuid]:
            if g.kind == GrantKind.ROLE and g.role_uuid is not None:
                if g.subject_type == SubjectType.USER:
                    add(g.role_uuid, RoleSource("user", t("source.direct"), g.uuid))
                else:
                    name = loaded.dept_names.get(g.dept_uuid, "")  # type: ignore[arg-type]
                    label = dept_source(name, g.include_sub)
                    add(g.role_uuid, RoleSource("dept", label, g.uuid))
            elif g.kind == GrantKind.POSITION and g.position_uuid is not None:
                label = t("source.position", name=loaded.positions[g.position_uuid].name)
                for rid in loaded.position_roles.get(g.position_uuid, ()):
                    if rid not in out or all(s.label != label for s in out[rid].sources):
                        add(rid, RoleSource("position", label, g.uuid))
        return out

    async def roles_of(self, users: Sequence[User]) -> dict[UUID, dict[UUID, EffectiveRole]]:
        able = [u for u in users if u.status != Status.DISABLED]
        loaded = await self._load(able) if able else None
        return {u.uuid: self._roles(u, loaded) if loaded else {} for u in users}

    async def roles(self, user: User) -> dict[UUID, EffectiveRole]:
        return (await self.roles_of([user]))[user.uuid]

    async def titles(self, users: Sequence[User]) -> dict[UUID, tuple[list[str], list[str]]]:
        loaded = await self._load(users)
        out: dict[UUID, tuple[list[str], list[str]]] = {}
        for u in users:
            held = {g.position_uuid for g in loaded.hits[u.uuid] if g.position_uuid is not None}
            out[u.uuid] = (
                [e.role.said("name") for e in self._roles(u, loaded).values() if e.role.is_builtin],
                [p.name for p in sorted((loaded.positions[i] for i in held), key=lambda p: p.sort)],
            )
        return out

    async def snapshots(
        self,
        user: User,
        apps: Sequence[App],
        *,
        roles: dict[UUID, EffectiveRole] | None = None,
    ) -> dict[UUID, AuthzSnapshot]:
        access = await AppEnablement.on(self.session).accessible(user, apps)
        if not access:
            return {a.uuid: AuthzSnapshot.denied() for a in apps}
        by_app: dict[UUID, list[Role]] = defaultdict(list)
        for e in (roles if roles is not None else await self.roles(user)).values():
            if e.role.app_uuid in access:
                by_app[e.role.app_uuid].append(e.role)
        rids = [r.uuid for rs in by_app.values() for r in rs]
        codes = await RoleService(self.session, Actor.system()).operation_codes(rids)
        menus = await visible_menus(self.session, access, rids)
        return {
            a.uuid: AuthzSnapshot(
                can_access=True,
                roles=sorted(r.code for r in by_app.get(a.uuid, ())),
                permissions=sorted({c for r in by_app.get(a.uuid, ()) for c in codes[r.uuid]}),
                menus=menus[a.uuid][0],
            )
            if a.uuid in access
            else AuthzSnapshot.denied()
            for a in apps
        }

    async def snapshot(self, user: User, app: App) -> AuthzSnapshot:
        return (await self.snapshots(user, [app]))[app.uuid]

    async def holders(self, role_uuids: Iterable[UUID]) -> dict[UUID, dict[UUID, list[Grant]]]:
        rids = list(dict.fromkeys(role_uuids))
        out: dict[UUID, dict[UUID, list[Grant]]] = {r: {} for r in rids}
        if not rids:
            return out
        roles_of_position = await self._roles_of_positions(rids)
        grants = list(
            await self.session.scalars(
                select(Grant).where(_granting(rids, roles_of_position)).order_by(Grant.id)
            )
        )
        for uid, hits in (await self.subjects.expand(grants)).items():
            for g in hits:
                targets = [g.role_uuid] if g.role_uuid else roles_of_position[g.position_uuid]
                for rid in targets:
                    out[rid].setdefault(uid, []).append(g)
        return out

    async def holder_counts(self, role_uuids: Iterable[UUID]) -> dict[UUID, int]:
        rids = list(dict.fromkeys(role_uuids))
        if not rids:
            return {}
        roles_of_position = await self._roles_of_positions(rids)
        granted = _granting(rids, roles_of_position)
        direct: dict[UUID, set[UUID]] = {r: set() for r in rids}
        own: dict[UUID, set[UUID]] = {r: set() for r in rids}
        below: dict[UUID, set[UUID]] = {r: set() for r in rids}
        for role, position, user, dept, include_sub in await self.session.execute(
            select(
                Grant.role_uuid,
                Grant.position_uuid,
                Grant.user_uuid,
                Grant.dept_uuid,
                Grant.include_sub,
            ).where(granted)
        ):
            for rid in [role] if role else roles_of_position[position]:
                if user is not None:
                    direct[rid].add(user)
                else:
                    (below if include_sub else own)[rid].add(dept)
        is_active = User.status == Status.ACTIVE
        chains = {
            d: path_uuids(path)
            for d, path in await self.session.execute(select(Dept.uuid, Dept.path))
        }
        people_in = dict(
            (
                await self.session.execute(
                    select(User.dept_uuid, func.count())
                    .where(is_active, User.dept_uuid.is_not(None))
                    .group_by(User.dept_uuid)
                )
            )
            .tuples()
            .all()
        )
        dept_of = dict(
            (
                await self.session.execute(
                    select(User.uuid, User.dept_uuid).where(
                        is_active, User.uuid.in_(select(Grant.user_uuid).where(granted))
                    )
                )
            )
            .tuples()
            .all()
        )
        out: dict[UUID, int] = {}
        for rid in rids:
            covered = {
                d
                for d, chain in chains.items()
                if d in own[rid] or not below[rid].isdisjoint(chain)
            }
            alone = sum(1 for u in direct[rid] if u in dept_of and dept_of[u] not in covered)
            out[rid] = alone + sum(people_in.get(d, 0) for d in covered)
        return out

    async def _roles_of_positions(self, role_uuids: list[UUID]) -> dict[UUID, set[UUID]]:
        out: dict[UUID, set[UUID]] = defaultdict(set)
        for pid, rid in await self.session.execute(
            select(PositionRole.position_uuid, PositionRole.role_uuid).where(
                PositionRole.role_uuid.in_(role_uuids)
            )
        ):
            out[pid].add(rid)
        return out

    async def usage(self, role: Role) -> RoleUsageOut:
        positions = list(
            await self.session.scalars(
                select(Position.name)
                .join(PositionRole, PositionRole.position_uuid == Position.uuid)
                .where(PositionRole.role_uuid == role.uuid)
            )
        )
        return {
            "grants": await self._count(Grant, Grant.role_uuid == role.uuid),
            "positions": positions,
            "holders": len((await self.holders([role.uuid]))[role.uuid]),
        }

    async def usage_numbers(self, role: Role) -> RoleUsageNumbers:
        return {
            "grants": await self._count(Grant, Grant.role_uuid == role.uuid),
            "positions": await self._count(PositionRole, PositionRole.role_uuid == role.uuid),
        }

    async def dept_grants(self, dept_uuid: UUID) -> int:
        return await self._count(Grant, Grant.dept_uuid == dept_uuid)

    async def _count(self, model: Any, *where: Any) -> int:
        return int(
            await self.session.scalar(select(func.count()).select_from(model).where(*where)) or 0
        )
