"""有效权限的计算（权限设计 §06）。

命中的授权 = 授予本人 ∪ 授予所在部门 ∪ 授予上级部门且含下级 —— 角色授权与数据授权同一规则。
有效角色 = 命中的角色授权 ∪ 命中岗位的默认角色（记录每个来源）；已停用用户为空。

★ 首版不加缓存：按索引查询，数万用户规模足够快。需要时再按「用户 + 授权版本号」缓存
  （总体设计 §13），计算入口只有这里，加缓存不影响调用方。
★ 每个计算都按「一批」写（一批用户、一批应用、一批角色），查询条数固定、不随数量增长；
  单个的（matched_grants、can_access、authz_snapshot、role_holders）是一批里只有一个的特例，
  规则只有一份。
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import AsyncIterator, Iterable, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..builtin import SUPER_ROLE_CODE
from ..common import advisory_lock
from ..db.models import (
    App,
    Dept,
    Grant,
    Menu,
    Operation,
    Position,
    PositionRole,
    Role,
    RoleMenu,
    RoleOperation,
    Tenant,
    TenantApp,
    User,
)
from ..errors import Conflict
from ..states import GrantKind, MenuType, Status, SubjectType

__all__ = [
    "RoleSource",
    "accessible_apps",
    "authz_snapshot",
    "authz_snapshots",
    "can_access",
    "dept_chain",
    "effective_roles",
    "expand_subjects",
    "match_users",
    "matched_grants",
    "role_holders",
    "roles_holders",
    "subject_filter",
    "super_guard",
    "visible_menu_tree",
]


def path_uuids(path: str | None) -> list[UUID]:
    """物化路径 → 部门链：根在前，自己在最后。"""
    return [UUID(p) for p in (path or "").strip("/").split("/") if p]


async def dept_chain(session: AsyncSession, dept_uuid: UUID | None) -> list[UUID]:
    """部门链：根在前，自己在最后（由物化路径解析）。数字员工没有部门 → 空。"""
    if dept_uuid is None:
        return []
    return path_uuids(await session.scalar(select(Dept.path).where(Dept.uuid == dept_uuid)))


def subject_filter(  # type: ignore[no-untyped-def]
    model: Any, user_uuid: UUID, dept_uuid: UUID | None, ancestors: Iterable[UUID]
):
    """角色授权与数据授权共用的命中条件。

    ★ 没有部门（数字员工）时只剩「授予本人」：不能写成 dept_uuid == None —— 那是
      IS NULL，会命中所有授给用户的行。
    """
    anc = list(ancestors)
    cond = [model.user_uuid == user_uuid]
    if dept_uuid is not None:
        cond.append(model.dept_uuid == dept_uuid)
    if anc:
        cond.append(and_(model.include_sub.is_(True), model.dept_uuid.in_(anc)))
    return or_(*cond)


async def match_users(
    session: AsyncSession, model: Any, users: Sequence[User], *where: Any
) -> dict[UUID, list[Any]]:
    """一批用户各自命中的授权行（model = Grant / DataAcl / DataTypeAcl），一共两条查询。

    命中规则同 subject_filter（那边是给要在 SQL 里分页、聚合的查询用的）。每个用户都在结果里，
    没有命中的是空列表；一行授给部门的授权会出现在它覆盖的每个用户名下。
    """
    if not users:
        return {}
    dept_ids = {u.dept_uuid for u in users if u.dept_uuid is not None}
    chains: dict[UUID, list[UUID]] = {}
    if dept_ids:
        rows = await session.execute(select(Dept.uuid, Dept.path).where(Dept.uuid.in_(dept_ids)))
        chains = {d: path_uuids(path) for d, path in rows}
    related = {x for chain in chains.values() for x in chain}
    cond = model.user_uuid.in_({u.uuid for u in users})
    hits = await session.scalars(
        select(model)
        .where(or_(cond, model.dept_uuid.in_(related)) if related else cond, *where)
        .order_by(model.id)
    )
    by_user: dict[UUID, list[Any]] = defaultdict(list)
    by_dept: dict[UUID, list[Any]] = defaultdict(list)
    for r in hits:
        if r.user_uuid is not None:
            by_user[r.user_uuid].append(r)
        else:
            by_dept[r.dept_uuid].append(r)
    out: dict[UUID, list[Any]] = {}
    for u in users:
        mine = list(by_user.get(u.uuid, ()))
        chain = chains.get(u.dept_uuid, []) if u.dept_uuid is not None else []
        for dept_uuid in reversed(chain):  # 所在部门在前，上级在后
            own = dept_uuid == u.dept_uuid
            mine += [r for r in by_dept.get(dept_uuid, ()) if own or r.include_sub]
        out[u.uuid] = mine
    return out


async def matched_grants(session: AsyncSession, user: User) -> list[Grant]:
    return (await match_users(session, Grant, [user]))[user.uuid]


@dataclass
class RoleSource:
    kind: str  # user | dept | position
    label: str
    grant_uuid: UUID


@dataclass
class EffectiveRole:
    role: Role
    sources: list[RoleSource] = field(default_factory=list)


async def effective_roles(session: AsyncSession, user: User) -> dict[UUID, EffectiveRole]:
    if user.status == Status.DISABLED:
        return {}
    grants = await matched_grants(session, user)
    dept_ids = {g.dept_uuid for g in grants if g.dept_uuid is not None}
    pos_ids = {g.position_uuid for g in grants if g.position_uuid is not None}
    role_ids = {g.role_uuid for g in grants if g.role_uuid is not None}
    dept_names: dict[UUID, str] = {}
    if dept_ids:
        rows = await session.execute(select(Dept.uuid, Dept.name).where(Dept.uuid.in_(dept_ids)))
        dept_names = dict(rows.tuples().all())
    pos_names: dict[UUID, str] = {}
    pos_roles: dict[UUID, list[UUID]] = defaultdict(list)
    if pos_ids:
        links = await session.execute(
            select(Position.uuid, Position.name, PositionRole.role_uuid)
            .outerjoin(PositionRole, PositionRole.position_uuid == Position.uuid)
            .where(Position.uuid.in_(pos_ids))
            .order_by(PositionRole.id)
        )
        for pid, name, rid in links:
            pos_names[pid] = name
            if rid is not None:
                pos_roles[pid].append(rid)
                role_ids.add(rid)
    if not role_ids:
        return {}
    roles = {r.uuid: r for r in await session.scalars(select(Role).where(Role.uuid.in_(role_ids)))}

    out: dict[UUID, EffectiveRole] = {}

    def add(role_uuid: UUID, source: RoleSource) -> None:
        out.setdefault(role_uuid, EffectiveRole(roles[role_uuid])).sources.append(source)

    for g in grants:
        if g.kind == GrantKind.ROLE and g.role_uuid is not None:
            if g.subject_type == SubjectType.USER:
                add(g.role_uuid, RoleSource("user", "直接授权", g.uuid))
            else:
                name = dept_names.get(g.dept_uuid, "")  # type: ignore[arg-type]
                label = f"部门：{name}{'（含下级）' if g.include_sub else ''}"
                add(g.role_uuid, RoleSource("dept", label, g.uuid))
        elif g.kind == GrantKind.POSITION and g.position_uuid is not None:
            label = f"岗位：{pos_names[g.position_uuid]}"
            for rid in pos_roles.get(g.position_uuid, ()):
                if rid not in out or all(s.label != label for s in out[rid].sources):
                    add(rid, RoleSource("position", label, g.uuid))
    return out


async def accessible_apps(
    session: AsyncSession, user: User, apps: Sequence[App], *, include_disabled_apps: bool = False
) -> set[UUID]:
    """用户能用这些应用里的哪些：租户可用 ∧ 租户开通了该应用 ∧ 用户、应用未停用（租户设计 §10）。

    租户开通了就全员可用，数字员工也一样 —— 它能干什么由直接授给它的权限决定（数字员工设计 §4）。
    include_disabled_apps：不看应用自己的启停（用户详情里要列出「停用了、但他有权用」的）。
    """
    from ..tenant.service import tenant_usable

    if user.status == Status.DISABLED or not apps:
        return set()
    tenant = (
        await session.execute(select(Tenant).where(Tenant.uuid == user.tenant_uuid))
    ).scalar_one()
    if not tenant_usable(tenant):
        return set()
    opened = set(
        await session.scalars(
            select(TenantApp.app_uuid).where(
                TenantApp.app_uuid.in_([a.uuid for a in apps]),
                TenantApp.tenant_uuid == user.tenant_uuid,
                TenantApp.status == Status.ACTIVE,
            )
        )
    )
    return {
        a.uuid
        for a in apps
        if (include_disabled_apps or a.status == Status.ACTIVE)
        # 「仅系统租户」的应用（运营中心）：别的租户就算有开通记录、建了同名角色，也不可访问
        and (tenant.is_system or not a.system_only)
        and (a.is_builtin or a.uuid in opened)
    }


async def can_access(session: AsyncSession, user: User, app: App) -> bool:
    return app.uuid in await accessible_apps(session, user, [app])


async def _visible_menus(
    session: AsyncSession, app_uuids: Iterable[UUID], role_uuids: Iterable[UUID]
) -> dict[UUID, tuple[list[dict[str, Any]], set[UUID]]]:
    """每个应用的可见菜单 → {应用: (菜单树, 可见的菜单 id)}。"""
    apps = list(app_uuids)
    rids = list(role_uuids)
    by_app: dict[UUID, list[Menu]] = {a: [] for a in apps}
    if apps:
        for m in await session.scalars(
            select(Menu).where(Menu.app_uuid.in_(apps)).order_by(Menu.sort, Menu.id)
        ):
            by_app[m.app_uuid].append(m)
    bound = (
        set(await session.scalars(select(RoleMenu.menu_uuid).where(RoleMenu.role_uuid.in_(rids))))
        if rids
        else set()
    )
    return {a: _menu_tree(menus, bound) for a, menus in by_app.items()}


def _menu_tree(menus: list[Menu], bound: set[UUID]) -> tuple[list[dict[str, Any]], set[UUID]]:
    """可见菜单 = 公共菜单 ∪ 角色绑定的菜单，再补上级目录（目录只在有可见子菜单时出现）。"""
    by_uuid = {m.uuid: m for m in menus}
    visible: set[UUID] = set()
    for m in menus:
        if m.type == MenuType.MENU and (m.is_public or m.uuid in bound):
            visible.add(m.uuid)
            parent = by_uuid.get(m.parent_uuid) if m.parent_uuid else None
            while parent is not None:
                visible.add(parent.uuid)
                parent = by_uuid.get(parent.parent_uuid) if parent.parent_uuid else None

    def build(parent: UUID | None) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for m in menus:
            if m.parent_uuid == parent and m.uuid in visible:
                if m.type == MenuType.DIR:
                    out.append({"name": m.name, "icon": m.icon, "children": build(m.uuid)})
                else:
                    out.append({"code": m.code, "name": m.name, "icon": m.icon, "path": m.path})
        return out

    return build(None), visible


async def visible_menu_tree(
    session: AsyncSession,
    app_uuid: UUID,
    role_uuids: Iterable[UUID],
) -> tuple[list[dict[str, Any]], set[UUID]]:
    return (await _visible_menus(session, [app_uuid], role_uuids))[app_uuid]


async def authz_snapshots(
    session: AsyncSession,
    user: User,
    apps: Sequence[App],
    *,
    roles: dict[UUID, EffectiveRole] | None = None,
) -> dict[UUID, dict[str, Any]]:
    """这个用户在每个应用里的授权快照。

    不可访问的应用，角色、操作码、菜单一律为空（应用接入设计 §14）。
    roles：已经算过 effective_roles 的直接传进来，不再算一遍。
    """
    access = await accessible_apps(session, user, apps)
    by_app: dict[UUID, list[Role]] = defaultdict(list)
    if access:
        eff = roles if roles is not None else await effective_roles(session, user)
        for e in eff.values():
            if e.role.app_uuid in access:
                by_app[e.role.app_uuid].append(e.role)
    rids = [r.uuid for rs in by_app.values() for r in rs]
    perms: dict[UUID, set[str]] = defaultdict(set)
    if rids:
        rows = await session.execute(
            select(RoleOperation.role_uuid, Operation.code)
            .join(Operation, Operation.uuid == RoleOperation.operation_uuid)
            .where(RoleOperation.role_uuid.in_(rids))
        )
        for rid, code in rows:
            perms[rid].add(code)
    menus = await _visible_menus(session, access, rids) if access else {}
    return {
        a.uuid: {
            "can_access": a.uuid in access,
            "roles": sorted(r.code for r in by_app.get(a.uuid, ())),
            "permissions": sorted({c for r in by_app.get(a.uuid, ()) for c in perms[r.uuid]}),
            "menus": menus[a.uuid][0] if a.uuid in access else [],
        }
        for a in apps
    }


async def authz_snapshot(session: AsyncSession, user: User, app: App) -> dict[str, Any]:
    """授权快照：只含该应用。"""
    return (await authz_snapshots(session, user, [app]))[app.uuid]


async def expand_subjects(session: AsyncSession, rows: Iterable[Any]) -> dict[UUID, list[Any]]:
    """把授权（角色授权或数据授权）展开为用户：返回 用户 → 命中的授权行（按传进来的次序）。"""
    items = list(rows)
    order = {id(r): i for i, r in enumerate(items)}
    out: dict[UUID, list[Any]] = {}
    by_dept: dict[UUID, list[Any]] = defaultdict(list)
    for r in items:
        if r.subject_type == SubjectType.USER:
            out.setdefault(r.user_uuid, []).append(r)
        else:
            by_dept[r.dept_uuid].append(r)
    if not by_dept:
        return out
    paths = dict(
        (await session.execute(select(Dept.uuid, Dept.path).where(Dept.uuid.in_(list(by_dept)))))
        .tuples()
        .all()
    )
    with_sub = {d for d, rs in by_dept.items() if any(r.include_sub for r in rs)}
    # 要看的部门：授权落在的，加上「含下级」的那些的全部下级
    covered = await session.execute(
        select(User.uuid, Dept.path)
        .join(Dept, Dept.uuid == User.dept_uuid)
        .where(
            or_(
                User.dept_uuid.in_(list(by_dept)),
                *(Dept.path.like(paths[d] + "%") for d in with_sub),
            )
        )
        .order_by(User.id)
    )
    for uid, path in covered:
        chain = path_uuids(path)
        for dept_uuid in chain:
            own = dept_uuid == chain[-1]
            hits = [r for r in by_dept.get(dept_uuid, ()) if own or r.include_sub]
            if hits:
                out.setdefault(uid, []).extend(hits)
    for rs in out.values():
        rs.sort(key=lambda r: order[id(r)])
    return out


async def roles_holders(
    session: AsyncSession, role_uuids: Iterable[UUID]
) -> dict[UUID, dict[UUID, list[Grant]]]:
    """每个角色的持有人（含已停用，调用方按需过滤）：直接授予该角色 + 授予带有它的岗位。"""
    rids = list(dict.fromkeys(role_uuids))
    out: dict[UUID, dict[UUID, list[Grant]]] = {r: {} for r in rids}
    if not rids:
        return out
    roles_of_position: dict[UUID, set[UUID]] = defaultdict(set)
    for pid, rid in await session.execute(
        select(PositionRole.position_uuid, PositionRole.role_uuid).where(
            PositionRole.role_uuid.in_(rids)
        )
    ):
        roles_of_position[pid].add(rid)
    cond = [Grant.role_uuid.in_(rids)]
    if roles_of_position:
        cond.append(Grant.position_uuid.in_(list(roles_of_position)))
    grants = list(await session.scalars(select(Grant).where(or_(*cond)).order_by(Grant.id)))
    for uid, hits in (await expand_subjects(session, grants)).items():
        for g in hits:
            targets = [g.role_uuid] if g.role_uuid else roles_of_position[g.position_uuid]  # type: ignore[index]
            for rid in targets:
                out[rid].setdefault(uid, []).append(g)  # type: ignore[index]
    return out


async def role_holders(session: AsyncSession, role_uuid: UUID) -> dict[UUID, list[Grant]]:
    return (await roles_holders(session, [role_uuid]))[role_uuid]


async def _assert_super_exists(session: AsyncSession) -> None:
    role_uuid = await session.scalar(select(Role.uuid).where(Role.code == SUPER_ROLE_CODE))
    if role_uuid is None:  # 内置角色尚未同步（只在测试的空库里出现）
        return
    holders = await role_holders(session, role_uuid)
    if holders:
        active = await session.scalar(
            select(User.uuid)
            .where(User.uuid.in_(list(holders)), User.status == Status.ACTIVE)
            .limit(1)
        )
        if active is not None:
            return
    raise Conflict("LAST_SUPER_ADMIN", "该操作会导致没有可用的超级管理员")


@asynccontextmanager
async def super_guard(session: AsyncSession) -> AsyncIterator[None]:
    """可能减少超级管理员的写操作包在这里：先串行化，变更后校验，失败抛错由请求事务整体回滚。

    ★ 串行化避免「两个管理员同时撤销两位超级管理员，各自检查都通过」（权限设计 §09）。
    """
    await advisory_lock(session, "uc_super_guard")
    yield
    await session.flush()
    await _assert_super_exists(session)
