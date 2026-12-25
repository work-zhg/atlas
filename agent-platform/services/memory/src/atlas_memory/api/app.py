from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any
from uuid import UUID

import httpx
from atlas_lifecycle import Drain
from atlas_opsapi import OpsGuard, OpsRoutes, TenantLifecycle
from atlas_servicekit import ServiceParams, install
from atlas_tenancy import TenantIsolation
from fastapi import FastAPI

from ..access.authz import Authz
from ..access.identity import IdentityRelay
from ..access.permissions import CachedPermissions, DataPermissions, UCDataPermissions
from ..access.usercenter import user_center
from ..db.models import Base, Entry, MemoryInstance, Revision, Topic
from ..db.session import get_sessionmaker
from ..errors import CATALOG
from ..params import memory_config
from ..settings import get_settings
from . import instances, scopes

__all__ = ["create_app"]


def create_app(
    *,
    perms: DataPermissions | None = None,
    uc_transport: httpx.AsyncBaseTransport | None = None,
) -> FastAPI:
    drain = Drain()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        settings = get_settings()
        config = memory_config()
        await config.register()
        live = ServiceParams(settings, config)
        await live.start()
        if perms is None:
            app.state.perms = CachedPermissions(UCDataPermissions(uc), settings.perm_cache_ttl_s)
        try:
            async with drain.running():
                yield
        finally:
            await live.stop()
            await uc.aclose()

    app = FastAPI(title="Atlas Memory", version="0.1.0", lifespan=lifespan)
    uc = user_center(get_settings(), uc_transport)
    app.state.authz = Authz(uc, lambda: get_settings().authz_ttl_s)
    if perms is not None:
        app.state.perms = perms
    app.add_middleware(IdentityRelay)

    drain.mount(app)

    app.include_router(scopes.router)
    app.include_router(instances.router)
    _mount_ops(app)
    install(app, catalog=CATALOG)
    app.add_middleware(TenantIsolation)
    return app


class MemoryTenantLifecycle(TenantLifecycle):
    purge_order = (Revision, Entry, Topic, MemoryInstance)

    async def create(self, tenant_uuid: UUID, params: dict[str, Any]) -> None:
        return None


def _mount_ops(app: FastAPI) -> None:
    settings = get_settings()
    key = settings.ops_api_key.get_secret_value() if settings.ops_api_key else None
    app.state.ops_guard = guard = OpsGuard(key)
    OpsRoutes.mount(
        app, guard, MemoryTenantLifecycle(get_sessionmaker(), base=Base), config=memory_config()
    )
