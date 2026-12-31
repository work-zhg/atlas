from __future__ import annotations

from uuid import UUID

from atlas_tenancy import TenantScope
from sqlalchemy.ext.asyncio import AsyncSession

from ..outbound import CallIdentity, use_identity
from ..settings import Settings
from .principal import Principal
from .service import AuthService
from .uc import UCClient

__all__ = ["OwnerIdentity"]


class OwnerIdentity:
    def __init__(
        self,
        session: AsyncSession,
        settings: Settings,
        uc: UCClient | None,
        *,
        caller_app: str = "unknown",
    ) -> None:
        self._auth = AuthService(session, settings, uc)
        self._caller_app = caller_app

    async def of(self, uid: UUID) -> Principal:
        tenant = str(TenantScope.require())
        use_identity(CallIdentity(uid, uid, tenant))
        return await self._auth.resolve(uid, uid, caller_app=self._caller_app, tenant_id=tenant)
