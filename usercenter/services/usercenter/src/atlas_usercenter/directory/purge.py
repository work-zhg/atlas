from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import Credential, Dept, User
from ..kernel.purge import delete_rows, purge_tables

__all__ = ["purge_tenant"]


async def purge_tenant(session: AsyncSession, tenant_uuid: UUID) -> dict[str, int]:
    user, dept, cred = User.table(), Dept.table(), Credential.table()
    users = select(user.c.uuid).where(user.c.tenant_uuid == tenant_uuid)
    out = await delete_rows(session, cred.name, cred.delete().where(cred.c.user_uuid.in_(users)))
    await session.execute(
        dept.update().where(dept.c.tenant_uuid == tenant_uuid).values(leader_uuid=None)
    )
    return out | await purge_tables(session, (User, Dept), tenant_uuid)
