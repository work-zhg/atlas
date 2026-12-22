from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from atlas_appconfig import ConfigRoutes, ConfigScope, LiveParams
from atlas_lifecycle import Drain
from atlas_opsapi import OpsGuard
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import exc as sa_exc

from ..errors import UCError
from ..params import uc_config
from ..settings import get_settings
from . import apps, auth, open, ops, org, perm, users

__all__ = ["create_app", "create_app_from_settings"]

logger = logging.getLogger("atlas_usercenter")


def create_app(*, cors_origins: list[str] | None = None) -> FastAPI:
    # 就绪探针、停机摘流
    drain = Drain()

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        # 系统参数（params.py）：没有的 key 登记一行，运营中心才看得到；读库里的值，
        # 之后跟着运营中心的修改刷新
        config = uc_config()
        await config.register()
        live = LiveParams(get_settings(), config)
        await live.start()
        try:
            async with drain.running():
                yield
        finally:
            await live.stop()

    app = FastAPI(title="Atlas User Center", version="0.1.0", lifespan=lifespan)
    if cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=cors_origins,
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )

    @app.exception_handler(UCError)
    async def _uc_error(_: Request, exc: UCError) -> JSONResponse:
        # 统一错误格式：{code, message, details}（总体设计 §10）
        return JSONResponse(
            status_code=exc.status_code,
            content={"code": exc.code, "message": exc.message, "details": exc.details},
        )

    @app.exception_handler(sa_exc.TimeoutError)
    async def _db_busy(_: Request, exc: sa_exc.TimeoutError) -> JSONResponse:
        """数据库连接池占满、等不到连接：503 + Retry-After（可重试），不是 500。"""
        logger.warning("数据库连接池占满：%s", exc)
        return JSONResponse(
            status_code=503,
            headers={"Retry-After": "2"},
            content={"code": "DB_BUSY", "message": "系统忙不过来了，请稍后重试", "details": {}},
        )

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content={
                "code": "VALIDATION_FAILED",
                "message": "请求参数不正确",
                "details": {"errors": exc.errors()},
            },
        )

    drain.mount(app)

    for r in (
        auth.router,
        org.router,
        users.router,
        apps.router,
        perm.router,
        open.router,
        ops.router,
    ):
        app.include_router(r)
    # 系统参数的运营接口 /ops/v1/configs：同样只认运营中心的签名
    app.include_router(
        ConfigRoutes(
            uc_config(),
            OpsGuard(get_settings().ops_api_key),
            scope=ConfigScope.SYSTEM,
            prefix="/ops/v1/configs",
        ).router
    )
    return app


def create_app_from_settings() -> FastAPI:
    """uvicorn 按导入串加载的工厂（多进程时每个进程各建一个）。"""
    return create_app(cors_origins=get_settings().cors_origins)
