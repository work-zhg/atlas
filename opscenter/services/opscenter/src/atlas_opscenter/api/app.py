from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
from atlas_appconfig import ConfigRoutes, ConfigScope, LiveParams
from atlas_jobs import JobScheduler
from atlas_lifecycle import Drain
from atlas_opsapi.guard import OpsGuard
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from ..access import AuthzSnapshotClient, CatalogSync, ModuleCatalog, PrincipalResolver
from ..db.session import get_sessionmaker
from ..errors import OpsError
from ..gateway import OpsClient, SystemRegistry
from ..params import ops_config, params_engine
from ..settings import OpsSettings, get_settings
from ..signup import SignupCounterSweep
from ..systems import SELF, system_registry
from ..tenants import OperationSweeper, StepRunner
from . import audit, me, setup, signup, systems, tenants

__all__ = ["create_app"]


def create_app(
    *,
    settings: OpsSettings | None = None,
    registry: SystemRegistry | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
    background: bool = True,
) -> FastAPI:
    """registry、transport 可注入（测试里登记假系统、换成进程内的 ASGI 应用）；
    background=False 不起后台任务，系统参数也不跟着库刷新（就用 settings 里现在的值）。"""
    settings = settings or get_settings()
    registry = registry or system_registry(settings)
    client = OpsClient(registry, settings, transport=transport)
    modules = ModuleCatalog(registry)
    uc = registry.user_center
    uc_open = AuthzSnapshotClient(
        lambda: uc.base_url, timeout=settings.call_timeout_s, transport=transport
    )
    jobs = JobScheduler()
    # 就绪探针、停机摘流
    drain = Drain()
    # 建引擎不连库：第一次读写系统参数才连
    params = params_engine(settings)
    config = ops_config(params)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        live: LiveParams | None = None
        if background:
            # 系统参数：没有的 key 登记一行，「系统参数」页才看得到；之后跟着修改刷新
            await config.register()
            live = LiveParams(settings, config)
            await live.start()
            sessions = get_sessionmaker()
            jobs.register(
                OperationSweeper(sessions, StepRunner(client), settings.lease_s),
                scope="instance",
                every=settings.sweep_interval_s,
            )
            jobs.register(
                SignupCounterSweep(sessions), scope="instance", every=settings.signup_sweep_s
            )
            # 自己的应用目录同步进用户中心、给系统租户开通：启动后马上一次，之后定时补
            jobs.register(
                CatalogSync(client, modules, settings.home_url),
                scope="instance",
                every=settings.catalog_sync_s,
            )
            jobs.start()
        try:
            async with drain.running():
                yield
        finally:
            if background:
                await jobs.stop()
            if live is not None:
                await live.stop()
            await client.aclose()
            await uc_open.aclose()
            await params.dispose()

    app = FastAPI(title="Atlas Ops Center", version="0.1.0", lifespan=lifespan)
    app.state.ops_client = client
    app.state.modules = modules
    app.state.resolver = PrincipalResolver(uc_open, modules, settings.authz_cache_s)
    app.state.catalog_sync = CatalogSync(client, modules, settings.home_url)
    app.state.jobs = jobs
    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origins,
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )

    @app.exception_handler(OpsError)
    async def _error(_: Request, exc: OpsError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"code": exc.code, "message": exc.message, "details": exc.details},
        )

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError) -> JSONResponse:
        # ★ 不回原样的输入：注册接口的请求体里有密码
        errors = [{k: v for k, v in e.items() if k not in ("input", "ctx")} for e in exc.errors()]
        return JSONResponse(
            status_code=422,
            content={
                "code": "VALIDATION_FAILED",
                "message": "请求参数不正确",
                "details": {"errors": errors},
            },
        )

    drain.mount(app)

    for r in (
        me.router,
        audit.router,
        tenants.router,
        setup.SetupRoutes,
        systems.router,
        signup.router,
        signup.public,
    ):
        app.include_router(r)
    # 自己的系统参数：和别的系统一样经「系统代理」来（自己登记成系统 opscenter），验自己那把运营密钥
    # ★ API 网关对含 /ops/ 段的路径一律 404，外面进不来
    app.include_router(
        ConfigRoutes(
            config,
            OpsGuard(settings.system_keys.get(SELF)),
            scope=ConfigScope.SYSTEM,
            prefix="/ops/v1/configs",
        ).router
    )
    return app
