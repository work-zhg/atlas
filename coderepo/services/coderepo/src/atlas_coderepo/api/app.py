"""代码仓库的 HTTP 应用。

管理接口（经 API 网关）+ 内部接口（集群内，给 Agent 平台）+ 运营接口（签名）。

★ 没有定时任务、不用 Redis、不缓存实例数据：两个副本无状态。
★ 三组接口在同一个端口：网关只登记 /v1/…（管理接口）；内部接口另外只收 X-Caller-App = atlas，
  经网关来的请求被写成 gateway，调不到；运营接口验签名。
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import httpx
from atlas_appconfig import LiveParams
from atlas_kmsclient import KmsClient
from atlas_lifecycle import Drain
from atlas_tenancy import TenantScope
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from ..errors import CodeRepoError
from ..params import coderepo_config
from ..settings import CodeRepoSettings, get_settings
from ..wiring import CodeRepo
from . import admin, internal
from .ops import mount_ops

__all__ = ["create_app"]


def create_app(
    *,
    settings: CodeRepoSettings | None = None,
    uc_transport: httpx.AsyncBaseTransport | None = None,
    host_transport: httpx.AsyncBaseTransport | None = None,
    kms: KmsClient | None = None,
) -> FastAPI:
    """uc_transport、host_transport、kms 可注入（测试：假用户中心、假 GitLab、LocalKms）。"""
    settings = settings or get_settings()
    # 就绪探针、停机摘流
    drain = Drain()
    cr = CodeRepo.build(settings, uc_transport=uc_transport, host_transport=host_transport, kms=kms)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        # 系统参数（params.py）：没有的 key 登记一行，运营中心才看得到；读库里的值，
        # 之后跟着运营中心的修改刷新（多数要重启才生效：客户端在 create_app 里就建好了）
        config = coderepo_config()
        await config.register()
        live = LiveParams(settings, config)
        await live.start()
        try:
            async with drain.running():
                yield
        finally:
            await live.stop()
            await cr.aclose()

    app = FastAPI(title="Atlas CodeRepo", version="0.1.0", lifespan=lifespan)
    app.state.coderepo = cr
    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origins,
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )

    @app.exception_handler(CodeRepoError)
    async def _error(_: Request, exc: CodeRepoError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"code": exc.code, "message": exc.message, "details": exc.details},
        )

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError) -> JSONResponse:
        # ★ 不回显输入：请求体里可能有令牌、私钥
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

    app.include_router(admin.router)
    app.include_router(internal.router)
    mount_ops(app)
    # 每个请求从「没有租户」开始，由操作人依赖进入
    app.add_middleware(_TenantIsolation)
    return app


class _TenantIsolation:
    """纯 ASGI：每个请求一个干净的租户上下文。"""

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        with TenantScope.isolated():
            await self.app(scope, receive, send)
