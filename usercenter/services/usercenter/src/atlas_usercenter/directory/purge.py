"""删企业时清掉它的人、部门、凭据。登录会话随人级联删除。"""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import Credential, Dept, User
from ..kernel.purge import delete_rows, purge_tables

__all__ = ["purge_tenant"]


async def purge_tenant(session: AsyncSession, tenant_uuid: UUID) -> dict[str, int]:
    user, dept, cred = User.__table__, Dept.__table__, Credential.__table__
    users = select(user.c.uuid).where(user.c.tenant_uuid == tenant_uuid)
    out = await delete_rows(session, cred.name, cred.delete().where(cred.c.user_uuid.in_(users)))
    # 用户、部门互相引用：先断开部门负责人
    await session.execute(
        dept.update().where(dept.c.tenant_uuid == tenant_uuid).values(leader_uuid=None)
    )
    # 用户之间（数字员工 → 负责人）、部门之间（上下级）的引用在同一条语句里删完，
    # 外键在语句结束时才检查
    return out | await purge_tables(session, (User, Dept), tenant_uuid)
