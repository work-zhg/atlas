"""权限相关的展示辅助（被用户 / 组织接口复用）。"""

from __future__ import annotations

from collections import defaultdict
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import Grant, Position, PositionRole, Role, User
from ..states import GrantKind, Status
from .effective import match_users

__all__ = ["positions_of", "roles_and_positions"]


async def positions_of(session: AsyncSession, user: User) -> list[str]:
    """用户的岗位 = 其命中的全部岗位授权（可多个，可经部门获得）。"""
    return (await roles_and_positions(session, [user]))[user.uuid][1]


async def roles_and_positions(
    session: AsyncSession, users: list[User]
) -> dict[UUID, tuple[list[str], list[str]]]:
    """一页用户各自的（内置角色名, 岗位名），规则同 effective_roles，但整页一起查。

    原先逐人算，每人十来条查询：601 人时人员管理一页 200 要 2.7 秒（多人验证 2026-12-14 #14）。
    """
    hits = await match_users(session, Grant, users)
    grants = [g for rows in hits.values() for g in rows]
    pos_ids = {g.position_uuid for g in grants if g.position_uuid is not None}
    role_ids = {g.role_uuid for g in grants if g.role_uuid is not None}
    pos_roles: dict[UUID, list[UUID]] = defaultdict(list)
    positions: dict[UUID, Position] = {}
    if pos_ids:
        for pid, rid in await session.execute(
            select(PositionRole.position_uuid, PositionRole.role_uuid).where(
                PositionRole.position_uuid.in_(pos_ids)
            )
        ):
            pos_roles[pid].append(rid)
            role_ids.add(rid)
        positions = {
            p.uuid: p
            for p in await session.scalars(select(Position).where(Position.uuid.in_(pos_ids)))
        }
    builtin: dict[UUID, str] = {}
    if role_ids:
        rows = await session.execute(
            select(Role.uuid, Role.name).where(Role.uuid.in_(role_ids), Role.is_builtin.is_(True))
        )
        builtin = dict(rows.tuples().all())

    out: dict[UUID, tuple[list[str], list[str]]] = {}
    for u in users:
        mine = hits[u.uuid]
        held = {g.position_uuid for g in mine if g.kind == GrantKind.POSITION}
        rids: list[UUID] = []
        if u.status != Status.DISABLED:  # 同 effective_roles：已停用的没有有效角色
            for g in mine:
                if g.role_uuid is not None:
                    rids.append(g.role_uuid)
                elif g.position_uuid is not None:
                    rids += pos_roles[g.position_uuid]
        ordered = sorted((positions[p] for p in held if p is not None), key=lambda p: p.sort)
        out[u.uuid] = (
            [builtin[r] for r in dict.fromkeys(rids) if r in builtin],
            [p.name for p in ordered],
        )
    return out
