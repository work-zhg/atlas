"""人的基本查询：按 id 取、只限人的操作、各租户的人数。"""

from __future__ import annotations

from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import User
from ..errors import Conflict, NotFound
from ..kernel.tenancy import platform_scope
from ..states import Status, UserType

__all__ = ["active_counts", "get_person", "human"]


def human(user: User, why: str) -> User:
    """只对人开放的管理台操作：数字员工的资料由来源应用维护，管理台只能停用 / 启用。"""
    if user.is_digital:
        raise Conflict("DIGITAL_READONLY", why)
    return user


async def get_person(session: AsyncSession, uuid: UUID) -> User:
    user = (await session.execute(select(User).where(User.uuid == uuid))).scalar_one_or_none()
    if user is None:
        raise NotFound("USER_NOT_FOUND", "用户不存在")
    return user


async def active_counts(
    session: AsyncSession, tenants: Sequence[UUID] | None = None
) -> dict[UUID, int]:
    """→ {租户: 未停用的人数}（不含数字员工）。只有数字，不含任何人。"""
    stmt = (
        select(User.tenant_uuid, func.count())
        .where(User.status == Status.ACTIVE, User.user_type == UserType.HUMAN)
        .group_by(User.tenant_uuid)
    )
    if tenants is not None:
        if not tenants:
            return {}
        stmt = stmt.where(User.tenant_uuid.in_(tenants))
    with platform_scope(session):
        return {t: int(n) for t, n in (await session.execute(stmt)).all()}
