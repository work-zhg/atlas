"""管理平台（serve 子命令）：管理接口、内部接口、运营接口、定时任务。

模型调用不经过这里（那是 gateway 子命令）。网关状态（Redis）在这里只用来：读线路冷却、账号异常
（页面上的状态），解除账号异常，按租户递增配置版本号并广播即时失效。
"""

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
    """perms、redis、probe_transport、uc_transport 可注入 —— 测试用内存实现、本机 Redis、假供应商、
    假用户中心。"""
    settings = get_settings()
    # 定时任务（检查账号、重算有效模型、删旧的调用记录）：运营接口 /ops/v1/jobs 看运行情况
    jobs = JobScheduler()
    # 就绪探针、停机摘流
    drain = Drain()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        # 系统参数（settings.py 的 param 字段）：没有的 key 登记一行，运营中心才看得到；
        # 读库里的值，之后跟着运营中心的修改刷新
        config = platform_config()
        await config.register()
        live = ServiceParams(settings, config)
        await live.start()
        if perms is None:  # 在读到系统参数之后：缓存多久取自它们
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
    # 账号密钥、客户端 Key 原文交 KMS 加解密；调用方 = 本服务的应用编码（model-gateway）
    app.state.secrets = ModelSecrets.connect(settings, caller=settings.uc_app_code)
    app.state.guard = AddressGuard(settings.upstream_allow_cidrs)
    # 用户中心的客户端：授权快照、模型的授权共用（构造不连网）
    uc = user_center(settings, outbound_headers, uc_transport)
    app.state.authz = Authz(uc, lambda: settings.authz_ttl_s)
    if perms is not None:
        _wire_perms(app, perms)
    # 身份请求头透传（auth.py）
    app.add_middleware(IdentityHeadersMiddleware)

    drain.mount(app)

    app.include_router(accounts.AccountsRouter)
    app.include_router(models.ModelsRouter)
    app.include_router(keys.KeysRouter)
    app.include_router(calls.CallsRouter)
    app.include_router(internal.router)
    app.include_router(market.MarketRouter)
    _mount_ops(app, jobs)
    # 请求号、访问日志、指标、错误翻译
    install(app, catalog=CATALOG)
    # 每个请求从「没有租户」开始：管理接口、内部接口由 verified_tenant 进入
    app.add_middleware(TenantIsolation)
    return app


class ModelGatewayTenantLifecycle(TenantLifecycle):
    """模型平台的租户接入。创建没有参数；初始化项「默认模型」添加模型市场里标了开通时默认添加的
    模型（market.DefaultAdoption）。删除只有数据库里的行（添加记录只是引用，市场模型不动），
    用户中心里登记的模型数据对象随租户在用户中心里一起删。调用记录是分区表，按租户删也一样。

    ★ 不知道租户状态：租户停用、到期后，管理接口里用户中心对这个人回答无权限；用户 Key 的
      私有模型由「重算用户 Key 的有效模型」任务收回（用户中心同样回答无权限）。
    """

    purge_order = (GwModelCall, GwRoute, GwAccount, GwApiKey, GwModel, GwMarketAdoption, GwAudit)

    def __init__(self, sessions: Any, **kw: Any) -> None:
        super().__init__(sessions, **kw)
        self.setup_items = (DefaultAdoption(sessions),)

    async def create(self, tenant_uuid: UUID, params: dict[str, Any]) -> None:
        return None


def _mount_ops(app: FastAPI, jobs: JobScheduler) -> None:
    """运营接口（/ops/v1）：租户的创建、删除，系统参数，系统任务。"""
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
    # 模型市场、参数写法的运营侧：同样先验运营签名（app.state.ops_guard）
    app.include_router(market.MarketOpsRoutes.router())
    app.include_router(styles.ops_router())


def _wire_perms(app: FastAPI, perms: Permissions) -> None:
    settings = get_settings()
    app.state.perms = perms
    app.state.subjects = SubjectsCache(perms, settings.perm_cache_ttl_s, settings.perm_stale_max_s)
