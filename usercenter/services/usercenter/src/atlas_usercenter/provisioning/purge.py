from __future__ import annotations

from typing import Protocol
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from ..auth.purge import purge_tenant as _auth
from ..authz.purge import purge_tenant as _authz
from ..catalog.purge import purge_tenant as _catalog
from ..dataperm.purge import purge_tenant as _dataperm
from ..directory.purge import purge_tenant as _directory
from ..kernel.purge import purge_tenant as _audit

__all__ = ["PURGES", "TenantPurge"]


class TenantPurge(Protocol):
    async def __call__(self, session: AsyncSession, tenant_uuid: UUID) -> dict[str, int]: ...


PURGES: tuple[TenantPurge, ...] = (_dataperm, _authz, _catalog, _directory, _auth, _audit)
