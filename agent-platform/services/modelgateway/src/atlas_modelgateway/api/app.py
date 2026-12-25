from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from typing import Any
from uuid import UUID

import httpx
from atlas_jobs import JobScheduler
from atlas_lifecycle import Drain
from atlas_notices import Notices
from atlas_opsapi import OpsGuard, OpsRoutes, TenantLifecycle
from atlas_redis import RedisConfig, RedisRuntime
from atlas_servicekit import ServiceParams, install, watch_jobs
from atlas_tenancy import TenantIsolation
from fastapi import FastAPI

from ..auth import Authz, IdentityHeadersMiddleware, outbound_headers
from ..db.models import (
    Base,
    GwAccount,
    GwApiKey,
    GwAudit,
    GwMarketAdoption,
    GwModel,
    GwModelCall,
    GwRoute,
)
from ..db.session import get_sessionmaker
from ..errors import CATALOG
from ..jobs import AccountCheck, CallRetentionJob, KeyRefresh, KmsRewrap
from ..kms import ModelSecrets
from ..market import DefaultAdoption
from ..notify import ConfigNotifier
from ..params import platform_config
from ..perms import Permissions, SubjectsCache, UCPermissions
from ..provider import ProviderCatalog
from ..settings import get_settings
from ..shared.health import RouteHealth
from ..shared.upstream import AddressGuard, UpstreamClient
from ..usercenter import user_center
from . import accounts, calls, internal, keys, market, models, styles

__all__ = ["create_app"]


def create_app(
    *,
    perms: Permissions | None = None,
    redis: Any | None = None,
    probe_transport: httpx.AsyncBaseTransport | None = None,
    redis_factory: Callable[[str], Any] | None = None,
    uc_transport: httpx.AsyncBaseTransport | None = None,
) -> FastAPI:
    settings = get_settings()
    jobs = JobScheduler()
    drain = Drain()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        config = platform_config()
        await config.register()
        live = ServiceParams(settings, config)
        await live.start()
        if perms is None:
            _wire_perms(app, UCPermissions(uc))
        owned_redis = None
        redis_rt: RedisRuntime | None = None
        state = redis
        if state is None and settings.redis_url:
            if redis_factory is not None:
                state = owned_redis = redis_factory(settings.redis_url)
            else:
                redis_rt = RedisRuntime(
                    RedisConfig(
                        url=settings.redis_url, service="modelgw-admin", login=settings.redis_login
                    )
                )
                state = redis_rt.commands
        app.state.redis_rt = redis_rt
        app.state.redis_state = state
        ConfigNotifier.connect(state, Notices(redis_rt.notices) if redis_rt is not None else None)
        app.state.health = health = RouteHealth(state)
        guard = app.state.guard
        app.state.probe_client = client = UpstreamClient(
            guard=guard, proxy=settings.egress_proxy, transport=probe_transport
        )
        sm = get_sessionmaker()
        if settings.account_check_interval_s > 0:
            jobs.register(
                AccountCheck(
                    sm,
                    secrets=app.state.secrets,
                    catalog=app.state.catalog,
                    guard=guard,
                    health=health,
                    client=client,
                    redis=state,
                ),
                scope="instance",
                every=settings.account_check_interval_s,
            )
        if settings.key_refresh_interval_s > 0:
            jobs.register(
                KeyRefresh(sm, app.state.perms, app.state.subjects, app.state.secrets, redis=state),
                scope="instance",
                every=settings.key_refresh_interval_s,
            )
            jobs.register(
                CallRetentionJob(sm, lambda: settings.call_retention_months, redis=state),
                scope="instance",
                every=86_400,
            )
        if settings.kms_rewrap_interval_s > 0:
            jobs.register(
                KmsRewrap(sm, app.state.secrets, redis=state),
                scope="instance",
                every=settings.kms_rewrap_interval_s,
            )
        jobs.start()
        watch_jobs(jobs)
        try:
            async with drain.running():
                yield
        finally:
            await jobs.stop()
            await live.stop()
            await client.aclose()
            await app.state.secrets.aclose()
            ConfigNotifier.connect(None)
            await uc.aclose()
            if redis_rt is not None:
                await redis_rt.aclose()
            elif owned_redis is not None:
                await owned_redis.aclose()

    app = FastAPI(title="Model Platform", version="1.0.0", lifespan=lifespan)
    app.state.jobs = jobs
    app.state.catalog = ProviderCatalog()
    app.state.secrets = ModelSecrets.connect(settings, caller=settings.uc_app_code)
    app.state.guard = AddressGuard(settings.upstream_allow_cidrs)
    uc = user_center(settings, outbound_headers, uc_transport)
    app.state.authz = Authz(uc, lambda: settings.authz_ttl_s)
    if perms is not None:
        _wire_perms(app, perms)
    app.add_middleware(IdentityHeadersMiddleware)

    drain.mount(app)

    app.include_router(accounts.AccountsRouter)
    app.include_router(models.ModelsRouter)
    app.include_router(keys.KeysRouter)
    app.include_router(calls.CallsRouter)
    app.include_router(internal.router)
    app.include_router(market.MarketRouter)
    _mount_ops(app, jobs)
    install(app, catalog=CATALOG)
    app.add_middleware(TenantIsolation)
    return app


class ModelGatewayTenantLifecycle(TenantLifecycle):
    purge_order = (GwModelCall, GwRoute, GwAccount, GwApiKey, GwModel, GwMarketAdoption, GwAudit)

    def __init__(self, sessions: Any, **kw: Any) -> None:
        super().__init__(sessions, **kw)
        self.setup_items = (DefaultAdoption(sessions),)

    async def create(self, tenant_uuid: UUID, params: dict[str, Any]) -> None:
        return None


def _mount_ops(app: FastAPI, jobs: JobScheduler) -> None:
    settings = get_settings()
    key = settings.ops_api_key.get_secret_value() if settings.ops_api_key else None
    app.state.ops_guard = guard = OpsGuard(key)
    OpsRoutes.mount(
        app,
        guard,
        ModelGatewayTenantLifecycle(get_sessionmaker(), base=Base),
        config=platform_config(),
        jobs=jobs,
    )
    app.include_router(market.MarketOpsRoutes.router())
    app.include_router(styles.ops_router())


def _wire_perms(app: FastAPI, perms: Permissions) -> None:
    settings = get_settings()
    app.state.perms = perms
    app.state.subjects = SubjectsCache(perms, settings.perm_cache_ttl_s, settings.perm_stale_max_s)
