"""权限相关的展示辅助（被用户 / 组织接口复用）。"""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import Dept, Grant, Position, PositionRole, Role, User
from ..states import GrantKind, Status
from .effective import matched_grants

__all__ = ["positions_of", "roles_and_positions"]


async def positions_of(session: AsyncSession, user: User) -> list[str]:
    """用户的岗位 = 其命中的全部岗位授权（可多个，可经部门获得）。"""
    ids = {
        g.position_uuid for g in await matched_grants(session, user) if g.kind == GrantKind.POSITION
    }
    if not ids:
        return []
    return list(
        await session.scalars(
            select(Position.name).where(Position.uuid.in_(ids)).order_by(Position.sort)
        )
    )


async def roles_and_positions(
    session: AsyncSession, users: list[User]
) -> dict[UUID, tuple[list[str], list[str]]]:
    """一页用户各自的（内置角色名, 岗位名），规则同 effective_roles 与 positions_of，但整页一起查。

    原先逐人算，每人十来条查询：601 人时人员管理一页 200 要 2.7 秒（多人验证 2026-12-14 #14）。
    命中规则同 effective.subject_filter：授予本人 ∪ 授予所在部门 ∪ 授予上级部门且含下级。
    """
    if not users:
        return {}
    dept_ids = {u.dept_uuid for u in users if u.dept_uuid is not None}
    chains: dict[UUID, list[UUID]] = {}
    if dept_ids:
        rows = await session.execute(select(Dept.uuid, Dept.path).where(Dept.uuid.in_(dept_ids)))
        chains = {d: [UUID(x) for x in (path or "").strip("/").split("/") if x] for d, path in rows}
    related = {x for chain in chains.values() for x in chain}
    cond = Grant.user_uuid.in_([u.uuid for u in users])
    grants = list(
        await session.scalars(
            select(Grant).where(or_(cond, Grant.dept_uuid.in_(related)) if related else cond)
        )
    )
    pos_ids = {g.position_uuid for g in grants if g.kind == GrantKind.POSITION and g.position_uuid}
    role_ids = {g.role_uuid for g in grants if g.kind == GrantKind.ROLE and g.role_uuid}
    pos_roles: dict[UUID, list[UUID]] = {}
    positions: dict[UUID, Position] = {}
    if pos_ids:
        links = await session.execute(
            select(PositionRole.position_uuid, PositionRole.role_uuid).where(
                PositionRole.position_uuid.in_(pos_ids)
            )
        )
        for pid, rid in links:
            pos_roles.setdefault(pid, []).append(rid)
            role_ids.add(rid)
        positions = {
            p.uuid: p
            for p in await session.scalars(select(Position).where(Position.uuid.in_(pos_ids)))
        }
    roles = (
        {r.uuid: r for r in await session.scalars(select(Role).where(Role.uuid.in_(role_ids)))}
        if role_ids
        else {}
    )

    out: dict[UUID, tuple[list[str], list[str]]] = {}
    for u in users:
        anc = set(chains.get(u.dept_uuid, [])[:-1]) if u.dept_uuid is not None else set()
        hit = [
            g
            for g in grants
            if g.user_uuid == u.uuid
            or (u.dept_uuid is not None and g.dept_uuid == u.dept_uuid)
            or (g.include_sub and g.dept_uuid in anc)
        ]
        names: dict[UUID, str] = {}
        if u.status != Status.DISABLED:  # 同 effective_roles：已停用的没有有效角色
            for g in hit:
                if g.kind == GrantKind.ROLE and g.role_uuid is not None:
                    rids = [g.role_uuid]
                elif g.kind == GrantKind.POSITION and g.position_uuid is not None:
                    rids = pos_roles.get(g.position_uuid, [])
                else:
                    continue
                for rid in rids:
                    role = roles.get(rid)
                    if role is not None and role.is_builtin:
                        names.setdefault(rid, role.name)
        held = {
            g.position_uuid
            for g in hit
            if g.kind == GrantKind.POSITION and g.position_uuid in positions
        }
        ordered = sorted((positions[pid] for pid in held), key=lambda p: p.sort)
        out[u.uuid] = (list(names.values()), [p.name for p in ordered])
    return out
