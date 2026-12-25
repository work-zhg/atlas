from __future__ import annotations

from atlas_kmsclient import KmsClient
from sqlalchemy.ext.asyncio import AsyncSession

from .access.authorization import Authorization
from .access.handler import CatalogEventHandler
from .access.key_access import AccessCache
from .access.usercenter import UserCenter
from .catalog.repository import ServiceRepository
from .catalog.service import ServiceCatalog
from .keys.service import ApiKeys
from .settings import GatewaySettings
from .upstream.gateway import UpstreamGateway

__all__ = ["api_keys", "authorization", "catalog"]


def catalog(
    session: AsyncSession,
    settings: GatewaySettings,
    uc: UserCenter,
    upstream: UpstreamGateway,
    *,
    platform: bool = False,
) -> ServiceCatalog:
    return ServiceCatalog(
        session, settings, upstream, CatalogEventHandler(session, uc), platform=platform
    )


def authorization(session: AsyncSession, uc: UserCenter, cache: AccessCache) -> Authorization:
    return Authorization(session, uc, cache, ServiceRepository(session))


def api_keys(
    session: AsyncSession, uc: UserCenter, cache: AccessCache, kms: KmsClient | None = None
) -> ApiKeys:
    return ApiKeys(session, authorization(session, uc, cache), kms)
