"""KMS 的 HTTP 应用：加解密接口（集群内）+ 管理接口（经 API 网关）+ 定时任务。

★ 根密钥在这里读：文件里一把都没有时 create_app 就失败，Pod 起不来，不带病运行。
★ 加解密接口和管理接口在同一个端口：网关只登记管理路径（/v1/me、/v1/keys、/v1/audit、/v1/root），
  外部连不到加解密；就算以后误登记，经网关来的请求 X-Caller-App 是 gateway，也不能加解密。
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
from atlas_appconfig import LiveParams
from atlas_jobs import JobScheduler
from atlas_lifecycle import Drain
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from ..errors import KmsError
from ..jobs import AuditPurgeJob, KeyRotationJob, VersionDestroyJob
from ..material import RootKeyring
from ..params import kms_config
from ..settings import KmsSettings, get_settings
from ..wiring import Kms
from . import audit, crypto, keys, me, root
from .configs import config_router

__all__ = ["create_app"]


def create_app(
    *,
    settings: KmsSettings | None = None,
    keyring: RootKeyring | None = None,
    uc_transport: httpx.AsyncBaseTransport | None = None,
    background: bool = True,
) -> FastAPI:
    """keyring、uc_transport 可注入（测试）；background=False 不起定时任务。"""
    settings = settings or get_settings()
    kms = Kms.build(settings, keyring=keyring, uc_transport=uc_transport)
    jobs = JobScheduler()
    # 就绪探针、停机摘流
    drain = Drain()
    config = kms_config()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        # 系统参数（params.py）：没有的 key 登记一行，管理台才看得到；读库里的值，
        # 之后跟着管理台的修改刷新
        await config.register()
        live = LiveParams(settings, config)
        await live.start()
        if background:
            jobs.register(
                KeyRotationJob(kms), scope="instance", every=settings.rotate_interval_s, jitter=60
            )
            jobs.register(
                VersionDestroyJob(kms),
                scope="instance",
                every=settings.destroy_interval_s,
                jitter=60,
            )
            jobs.register(
                AuditPurgeJob(kms), scope="instance", every=settings.purge_interval_s, jitter=60
            )
            jobs.start()
        try:
            async with drain.running():
                yield
        finally:
            await live.stop()
            if background:
                await jobs.stop()
            await kms.aclose()

    app = FastAPI(title="Atlas KMS", version="0.1.0", lifespan=lifespan)
    app.state.kms = kms
    app.state.jobs = jobs
    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origins,
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )

    @app.exception_handler(KmsError)
    async def _error(_: Request, exc: KmsError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"code": exc.code, "message": exc.message, "details": exc.details},
        )

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError) -> JSONResponse:
        # ★ 不回显输入：请求体里可能有明文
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

    # 带上当前根密钥编号：滚动重启换根时看得出各副本加载的是哪一把
    drain.mount(app, detail=lambda: {"root": kms.keyring.current().root_id})

    for r in (crypto.router, me.router, keys.router, audit.router, root.router):
        app.include_router(r)
    app.include_router(config_router(config, kms.authz))
    return app
