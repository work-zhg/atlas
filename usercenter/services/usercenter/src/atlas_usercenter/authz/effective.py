"""有效权限的计算（权限设计 §06，c4-model/usercenter/code-authz.html EffectivePermissions）。

命中规则见 directory/subjects.py（角色授权与数据授权同一规则）。
有效角色 = 命中的角色授权 ∪ 命中岗位的默认角色（记录每个来源）；已停用用户为空。

★ 首版不加缓存：按索引查询，数万用户规模足够快。需要时再按「用户 + 授权版本号」缓存
  （总体设计 §13），计算入口只有这里，加缓存不影响调用方。
★ 每个计算都按「一批」写（一批用户、一批应用、一批角色），查询条数固定、不随数量增长；
  单个的（roles、snapshot）是一批里只有一个的特例，规则只有一份。
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from typing import Any, TypedDict
from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..catalog.enablement import AppEnablement
from ..catalog.menus import MenuNode, visible_menus
from ..catalog.roles import RoleService
from ..db.models import App, Dept, Grant, Position, PositionRole, Role, User
from ..directory.subjects import SubjectResolver
from ..kernel.audit import Actor
from ..states import GrantKind, Status, SubjectType

__all__ = ["AuthzSnapshot", "EffectivePermissions", "EffectiveRole", "RoleSource"]


@dataclass
class RoleSource:
    kind: str  # user | dept | position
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
    """一个人在一个应用里能做什么：给业务系统的答案。不可访问的应用，后三样一律为空。"""

    can_access: bool = False
    #: 角色编码
    roles: list[str] = field(default_factory=list)
    #: 操作码
    permissions: list[str] = field(default_factory=list)
    #: 可见菜单（树）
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
    """一批用户命中的授权，和用得到的部门名、岗位、角色。"""

    hits: dict[UUID, list[Grant]]
    dept_names: dict[UUID, str]
    positions: dict[UUID, Position]
    #: {岗位: 它的默认角色}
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


class EffectivePermissions:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.subjects = SubjectResolver(session)

    # ───────────────────────────── 有效角色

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
            out.setdefault(role_uuid, EffectiveRole(loaded.roles[role_uuid])).sources.append(source)

        for g in loaded.hits[user.uuid]:
            if g.kind == GrantKind.ROLE and g.role_uuid is not None:
                if g.subject_type == SubjectType.USER:
                    add(g.role_uuid, RoleSource("user", "直接授权", g.uuid))
                else:
                    name = loaded.dept_names.get(g.dept_uuid, "")  # type: ignore[arg-type]
                    label = f"部门：{name}{'（含下级）' if g.include_sub else ''}"
                    add(g.role_uuid, RoleSource("dept", label, g.uuid))
            elif g.kind == GrantKind.POSITION and g.position_uuid is not None:
                label = f"岗位：{loaded.positions[g.position_uuid].name}"
                for rid in loaded.position_roles.get(g.position_uuid, ()):
                    if rid not in out or all(s.label != label for s in out[rid].sources):
                        add(rid, RoleSource("position", label, g.uuid))
        return out

    async def roles_of(self, users: Sequence[User]) -> dict[UUID, dict[UUID, EffectiveRole]]:
        """→ {用户: {角色: 有效角色和它的全部来源}}。每个用户都在结果里。"""
        able = [u for u in users if u.status != Status.DISABLED]
        loaded = await self._load(able) if able else None
        return {u.uuid: self._roles(u, loaded) if loaded else {} for u in users}

    async def roles(self, user: User) -> dict[UUID, EffectiveRole]:
        return (await self.roles_of([user]))[user.uuid]

    async def titles(self, users: Sequence[User]) -> dict[UUID, tuple[list[str], list[str]]]:
        """人员列表上的两列 → {用户: (内置角色名, 岗位名)}，整页一起查。

        岗位 = 命中的全部岗位授权（可多个，可经部门获得）；已停用的人岗位照列，没有有效角色。
        """
        loaded = await self._load(users)
        out: dict[UUID, tuple[list[str], list[str]]] = {}
        for u in users:
            held = {g.position_uuid for g in loaded.hits[u.uuid] if g.position_uuid is not None}
            out[u.uuid] = (
                [e.role.name for e in self._roles(u, loaded).values() if e.role.is_builtin],
                [p.name for p in sorted((loaded.positions[i] for i in held), key=lambda p: p.sort)],
            )
        return out

    # ───────────────────────────── 授权快照

    async def snapshots(
        self,
        user: User,
        apps: Sequence[App],
        *,
        roles: dict[UUID, EffectiveRole] | None = None,
    ) -> dict[UUID, AuthzSnapshot]:
        """这个用户在每个应用里的授权快照。

        不可访问的应用，角色、操作码、菜单一律为空（应用接入设计 §14）。
        roles：已经算过有效角色的直接传进来，不再算一遍。
        """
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
        """授权快照：只含该应用。"""
        return (await self.snapshots(user, [app]))[app.uuid]

    # ───────────────────────────── 角色给了谁

    async def holders(self, role_uuids: Iterable[UUID]) -> dict[UUID, dict[UUID, list[Grant]]]:
        """每个角色的持有人（含已停用，调用方按需过滤）：直接授予该角色 + 授予带有它的岗位。"""
        rids = list(dict.fromkeys(role_uuids))
        out: dict[UUID, dict[UUID, list[Grant]]] = {r: {} for r in rids}
        if not rids:
            return out
        roles_of_position: dict[UUID, set[UUID]] = defaultdict(set)
        for pid, rid in await self.session.execute(
            select(PositionRole.position_uuid, PositionRole.role_uuid).where(
                PositionRole.role_uuid.in_(rids)
            )
        ):
            roles_of_position[pid].add(rid)
        cond = [Grant.role_uuid.in_(rids)]
        if roles_of_position:
            cond.append(Grant.position_uuid.in_(list(roles_of_position)))
        grants = list(
            await self.session.scalars(select(Grant).where(or_(*cond)).order_by(Grant.id))
        )
        for uid, hits in (await self.subjects.expand(grants)).items():
            for g in hits:
                targets = [g.role_uuid] if g.role_uuid else roles_of_position[g.position_uuid]
                for rid in targets:
                    out[rid].setdefault(uid, []).append(g)
        return out

    async def usage(self, role: Role) -> RoleUsageOut:
        """删角色的影响面（租户里看）：几条授权、哪些岗位带着它、多少人因此有它。"""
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
        """删应用内置角色的影响面（运营接口看，在跨租户范围里调）：各租户授了多少只给数字，
        不给租户里的岗位名、人。"""
        return {
            "grants": await self._count(Grant, Grant.role_uuid == role.uuid),
            "positions": await self._count(PositionRole, PositionRole.role_uuid == role.uuid),
        }

    async def dept_grants(self, dept_uuid: UUID) -> int:
        """直接授给这个部门的授权有几条：删部门的影响面。"""
        return await self._count(Grant, Grant.dept_uuid == dept_uuid)

    async def _count(self, model: Any, *where: Any) -> int:
        return int(
            await self.session.scalar(select(func.count()).select_from(model).where(*where)) or 0
        )
