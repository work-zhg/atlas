"""报表平台的 HTTP 应用。

管理接口、取数接口（经 API 网关 /report/v1/…）+ 运营接口（/ops/v1，运营中心签名；登记平台提供的
连接由提供方签名；网关不转发）。

★ 无状态、可加副本：取数结果、合并锁、同时查询槽位都在 Redis；表结构核对是每个副本都跑的实例任务，
  按行抢活、不选主。
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
from atlas_kmsclient import KmsClient
from atlas_lifecycle import Drain
from atlas_opsapi import OpsGuard, OpsRoutes
from atlas_redis import RedisClient
from atlas_servicekit import ServiceParams, install, watch_jobs
from atlas_tenancy import TenantIsolation
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from ..connections.guard import Resolver
from ..errors import CATALOG
from ..ops import ReportTenantLifecycle
from ..params import Params
from ..settings import ReportSettings, get_settings
from ..wiring import Report
from . import connections, dashboards, datasets, me, provided, query

__all__ = ["create_app"]


def create_app(
    *,
    settings: ReportSettings | None = None,
    uc_transport: httpx.AsyncBaseTransport | None = None,
    kms: KmsClient | None = None,
    redis: RedisClient | None = None,
    resolver: Resolver | None = None,
    params: Params | None = None,
) -> FastAPI:
    """uc_transport、kms、redis、resolver、params 可注入（测试：假用户中心、LocalKms、测试用解析）
    。"""
    settings = settings or get_settings()
    # 就绪探针、停机摘流
    drain = Drain()
    rp = Report.build(
        settings, uc_transport=uc_transport, kms=kms, redis=redis, resolver=resolver, params=params
    )

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        await rp.config.register()
        # settings.py 的 param 字段：读库里的值，之后跟着运营中心的修改刷新
        live = ServiceParams(settings, rp.config)
        await live.start()
        if settings.schema_check_every_s > 0:
            rp.jobs.register(
                rp.schema_job(), scope="instance", every=settings.schema_check_every_s, jitter=60
            )
        rp.jobs.start()
        watch_jobs(rp.jobs)
        try:
            async with drain.running():
                yield
        finally:
            await live.stop()
            await rp.aclose()

    app = FastAPI(title="Atlas Report", version="0.1.0", lifespan=lifespan)
    app.state.report = rp
    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origins,
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )

    drain.mount(app)

    for module in (me, connections, datasets, dashboards, query, provided):
        app.include_router(module.router)
    key = settings.ops_api_key.get_secret_value() if settings.ops_api_key else None
    OpsRoutes.mount(
        app,
        OpsGuard(key),
        ReportTenantLifecycle(rp.sessions, redis=rp.redis, service=settings.redis_service),
        config=rp.config,
        jobs=rp.jobs,
    )
    # 请求号、访问日志、指标、错误翻译
    install(app, catalog=CATALOG)
    # 每个请求从「没有企业」开始，由身份依赖进入
    app.add_middleware(TenantIsolation)
    return app
