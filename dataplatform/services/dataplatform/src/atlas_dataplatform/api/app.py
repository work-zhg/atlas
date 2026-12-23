"""数据平台服务：运营接口（/ops/v1，运营中心签名）和「数据平台」模块用的运维接口（/ops/v1/pipeline）。

没有给浏览器直接用的接口，不经 API 网关：页面在运营中心里，由它代为转发。
★ 无状态、可加副本：调度、对账每个副本都跑，靠唯一约束和行锁，不选主。
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from atlas_appconfig import LiveParams
from atlas_lifecycle import Drain
from atlas_opsapi import OpsGuard, OpsRoutes
from atlas_tenancy import TenantScope
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from ..errors import PlatformError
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
        live = LiveParams(settings, dp.config)
        await live.start()
        await dp.prepare()
        dp.register_service_jobs()
        dp.jobs.start()
        try:
            async with drain.running():
                yield
        finally:
            await live.stop()
            await dp.aclose()

    app = FastAPI(title="Atlas Data Platform", version="0.1.0", lifespan=lifespan)
    app.state.platform = dp

    @app.exception_handler(PlatformError)
    async def _error(_: Request, exc: PlatformError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"code": exc.code, "message": exc.message, "details": exc.details},
        )

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError) -> JSONResponse:
        errors = [
            {"loc": e.get("loc"), "msg": e.get("msg"), "type": e.get("type")} for e in exc.errors()
        ]
        return JSONResponse(
            status_code=422,
            content={
                "code": "VALIDATION_FAILED",
                "message": "请求参数不正确",
                "details": {"errors": errors},
            },
        )

    drain.mount(app)
    key = settings.ops_api_key.get_secret_value() if settings.ops_api_key else None
    guard = OpsGuard(key)
    ops = OpsRoutes(
        guard, DataTenantLifecycle(dp.sessions, dp.outlets), config=dp.config, jobs=dp.jobs
    )
    ops.router.include_router(PipelineRoutes(dp, ops.dependency()).router)
    app.include_router(ops.router)
    # 每个请求从「没有企业」开始
    app.add_middleware(_TenantIsolation)
    return app


class _TenantIsolation:
    """纯 ASGI：每个请求一个干净的企业上下文。"""

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        with TenantScope.isolated():
            await self.app(scope, receive, send)
