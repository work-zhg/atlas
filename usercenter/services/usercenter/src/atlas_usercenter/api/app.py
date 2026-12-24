from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from atlas_appconfig import ConfigRoutes, ConfigScope
from atlas_lifecycle import Drain
from atlas_opsapi import OpsGuard
from atlas_servicekit import ServiceParams, install
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from ..errors import CATALOG
from ..params import uc_config
from ..settings import get_settings
from . import apps, auth, open, ops, org, perm, users

__all__ = ["create_app"]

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
        live = ServiceParams(get_settings(), config)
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
    # 请求号、访问日志、指标、错误翻译
    install(app, catalog=CATALOG)
    return app
