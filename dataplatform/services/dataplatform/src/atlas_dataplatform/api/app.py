"""数据平台服务：运营接口（/ops/v1，运营中心签名）和「数据平台」模块用的运维接口（/ops/v1/pipeline）。

没有给浏览器直接用的接口，不经 API 网关：页面在运营中心里，由它代为转发。
★ 无状态、可加副本：调度、对账每个副本都跑，靠唯一约束和行锁，不选主。
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from atlas_lifecycle import Drain
from atlas_opsapi import OpsGuard, OpsRoutes
from atlas_servicekit import ServiceParams, install, watch_jobs
from atlas_tenancy import TenantIsolation
from fastapi import FastAPI

from ..errors import CATALOG
from ..ops import DataTenantLifecycle
from ..settings import PlatformSettings, get_settings
from ..wiring import DataPlatform
from .pipeline import PipelineRoutes

__all__ = ["create_app"]


def create_app(
    *, settings: PlatformSettings | None = None, platform: DataPlatform | None = None
) -> FastAPI:
    """platform 可注入（测试）。"""
    settings = settings or get_settings()
    drain = Drain()
    dp = platform or DataPlatform.build(settings)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        await dp.config.register()
        # settings.py 的 param 字段：读库里的值，之后跟着运营中心的修改刷新
        live = ServiceParams(settings, dp.config)
        await live.start()
        await dp.prepare()
        dp.register_service_jobs()
        dp.jobs.start()
        watch_jobs(dp.jobs)
        try:
            async with drain.running():
                yield
        finally:
            await live.stop()
            await dp.aclose()

    app = FastAPI(title="Atlas Data Platform", version="0.1.0", lifespan=lifespan)
    app.state.platform = dp

    drain.mount(app)
    key = settings.ops_api_key.get_secret_value() if settings.ops_api_key else None
    guard = OpsGuard(key)
    ops = OpsRoutes(
        guard, DataTenantLifecycle(dp.sessions, dp.outlets), config=dp.config, jobs=dp.jobs
    )
    ops.router.include_router(PipelineRoutes(dp, ops.dependency()).router)
    app.include_router(ops.router)
    # 请求号、访问日志、指标、错误翻译
    install(app, catalog=CATALOG)
    # 每个请求从「没有企业」开始
    app.add_middleware(TenantIsolation)
    return app
