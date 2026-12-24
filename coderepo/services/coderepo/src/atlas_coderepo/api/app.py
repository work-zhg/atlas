"""代码仓库的 HTTP 应用。

管理接口（经 API 网关）+ 内部接口（集群内，给 Agent 平台）+ 运营接口（签名）。

★ 没有定时任务、不用 Redis、不缓存实例数据：两个副本无状态。
★ 三组接口在同一个端口：网关只登记 /v1/…（管理接口）；内部接口另外只收 X-Caller-App = atlas，
  经网关来的请求被写成 gateway，调不到；运营接口验签名。
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
from atlas_kmsclient import KmsClient
from atlas_lifecycle import Drain
from atlas_servicekit import ServiceParams, install
from atlas_tenancy import TenantIsolation
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from ..errors import CATALOG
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
        live = ServiceParams(settings, config)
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

    drain.mount(app)

    app.include_router(admin.router)
    app.include_router(internal.router)
    mount_ops(app)
    # 请求号、访问日志、指标、错误翻译
    install(app, catalog=CATALOG)
    # 每个请求从「没有租户」开始，由操作人依赖进入
    app.add_middleware(TenantIsolation)
    return app
