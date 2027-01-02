from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any
from uuid import UUID

from atlas_jobs import JobScheduler
from atlas_lifecycle import Drain
from atlas_opsapi import OpsGuard, OpsRoutes, TenantLifecycle
from atlas_servicekit import ServiceParams, install, watch_jobs
from atlas_tenancy import TenantIsolation
from fastapi import FastAPI
from starlette.types import Receive, Scope, Send

from ..access.identity import IdentityHeadersMiddleware
from ..access.key_access import AccessCache
from ..access.usercenter import UserCenter, UserCenterGateway
from ..db.models import (
    ApiKey,
    Base,
    McpAudit,
    McpDataObject,
    McpKeyScope,
    McpService,
    McpTool,
)
from ..db.session import get_sessionmaker
from ..errors import CATALOG
from ..invocation import trace
from ..invocation.service import ToolInvocation
from ..kms import kms_client
from ..maintainer import KmsRewrap, ToolRefresh
from ..params import gateway_config
from ..settings import get_settings
from ..upstream.gateway import UpstreamGateway
from . import internal, keys, scope, services
from .endpoint import McpEndpoint

__all__ = ["create_app"]

_MCP_PATHS = ("/mcp/{service}", "/mcp/{service}/")


class _McpRoute:
    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        await scope["app"].state.mcp_endpoint(scope, receive, send)


def create_app(*, uc: UserCenter | None = None) -> FastAPI:
    settings = get_settings()
    trace.setup(settings.otel_endpoint)
    jobs = JobScheduler()
    drain = Drain()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        config = gateway_config()
        await config.register()
        live = ServiceParams(settings, config)
        await live.start()
        owned: UserCenterGateway | None = None
        if uc is None:
            owned = UserCenterGateway(settings.uc_base_url, snapshot_ttl_s=settings.authz_ttl_s)
            _wire(app, owned)
        kms = app.state.kms = kms_client(settings)
        upstream = UpstreamGateway(settings, kms)
        app.state.upstream = upstream
        grant_secret = (
            settings.identity_grant_secret.get_secret_value()
            if settings.identity_grant_secret
            else ""
        )
        invocation = ToolInvocation(
            get_sessionmaker(), app.state.uc, app.state.access, upstream, grant_secret=grant_secret
        )
        app.state.invocation = invocation
        endpoint = McpEndpoint(invocation)
        app.state.mcp_endpoint = endpoint
        if settings.maintainer_tick_s > 0:
            jobs.register(
                ToolRefresh(app.state.uc, upstream),
                scope="instance",
                every=settings.maintainer_tick_s,
            )
        if settings.kms_rewrap_interval_s > 0:
            jobs.register(KmsRewrap(kms), scope="instance", every=settings.kms_rewrap_interval_s)
        await endpoint.start()
        jobs.start()
        watch_jobs(jobs)
        try:
            async with drain.running():
                yield
        finally:
            await endpoint.stop()
            await jobs.stop()
            await live.stop()
            await upstream.aclose()
            await kms.aclose()
            if owned is not None:
                await owned.aclose()

    app = FastAPI(title="MCP Gateway", version="0.2.0", lifespan=lifespan)
    app.state.jobs = jobs
    if uc is not None:
        _wire(app, uc)
    app.add_middleware(IdentityHeadersMiddleware)

    drain.mount(app)

    route: Any = _McpRoute()
    for path in _MCP_PATHS:
        app.add_route(path, route, methods=["GET", "POST", "DELETE"], include_in_schema=False)

    for part in (services, scope, keys):
        app.include_router(part.router)
    app.include_router(internal.router)
    _mount_ops(app, jobs)
    install(app, catalog=CATALOG)
    app.add_middleware(TenantIsolation)
    return app


class McpGatewayTenantLifecycle(TenantLifecycle):
    purge_order = (McpAudit, McpDataObject, McpKeyScope, McpTool, ApiKey, McpService)

    async def create(self, tenant_uuid: UUID, params: dict[str, Any]) -> None:
        return None


def _mount_ops(app: FastAPI, jobs: JobScheduler) -> None:
    settings = get_settings()
    key = settings.ops_api_key.get_secret_value() if settings.ops_api_key else None
    app.state.ops_guard = guard = OpsGuard(key)
    OpsRoutes.mount(
        app,
        guard,
        McpGatewayTenantLifecycle(get_sessionmaker(), base=Base),
        config=gateway_config(),
        jobs=jobs,
    )


def _wire(app: FastAPI, uc: UserCenter) -> None:
    app.state.uc = uc
    app.state.access = AccessCache(uc, get_settings().perm_cache_ttl_s)
