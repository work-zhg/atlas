from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from atlas_jobs import JobScheduler
from atlas_lifecycle import Drain
from atlas_servicekit import ServiceParams, install, legacy_detail, watch_jobs
from atlas_tenancy import TenantIsolation, TenantScope
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from qdrant_client.http.exceptions import ResponseHandlingException

from ..access.auth import IdentityHeadersMiddleware
from ..document.storage import StorageNotConfigured
from ..jobs import EnhanceCacheCleanup, IngestSweep, RetrievalLogCleanup
from ..runtime import Runtime, build_runtime
from ..settings import get_settings
from ..telemetry import setup_telemetry, shutdown_telemetry, trace_requests
from . import datasets, search, sets
from .ops import mount_ops

__all__ = ["create_app"]

logger = logging.getLogger(__name__)


def create_app(*, runtime: Runtime | None = None, cors_origins: list[str] | None = None) -> FastAPI:
    """runtime 可注入 —— 测试用内存 Qdrant、假模型、内联投递。

    入口按功能分：管理接口（api/datasets.py、api/sets.py）和检索接口（api/search.py），都在 /v1，
    不按调用方分。CLI 智能体经 MCP 网关调检索接口（知识库登记成网关上的平台服务），
    本服务不开 MCP 端点。
    """
    # 定时任务（入库巡检）：lifespan 里注册、启动；运营接口 /ops/v1/jobs 看运行情况
    jobs = JobScheduler()
    # 就绪探针、停机摘流
    drain = Drain()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        # 后台任务（入库巡检）不继承启动方的租户：它在系统范围里取待办，再逐个进入租户
        with TenantScope.isolated():
            async with _lifespan(app):
                yield

    @asynccontextmanager
    async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
        owned = runtime is None
        app.state.runtime = runtime or build_runtime(get_settings())
        # 存储份额：上传前判，和运营接口改份额用同一个；系统参数在这里登记（没有的补默认值）
        app.state.runtime.capacity = app.state.capacity
        await app.state.capacity.config.register()
        # 设置里的系统参数（settings.py 的 param 字段）：读库里的值，之后跟着运营中心的修改刷新
        live = ServiceParams(app.state.runtime.settings, app.state.capacity.config)
        await live.start()
        if owned:
            setup_telemetry(app.state.runtime.settings)
        interval = app.state.runtime.settings.ingest_sweep_interval_s
        if interval > 0:
            jobs.register(IngestSweep(app.state.runtime), scope="instance", every=interval)
            # 入库增强缓存每天清一次过期的（保留 30 天）；检索记录每天清一次（保留天数是系统参数）
            jobs.register(EnhanceCacheCleanup(), scope="instance", every=24 * 3600)
            jobs.register(
                RetrievalLogCleanup(app.state.capacity.config), scope="instance", every=24 * 3600
            )
        jobs.start()
        watch_jobs(jobs)
        try:
            async with drain.running():
                yield
        finally:
            await jobs.stop()
            await live.stop()
            if owned:
                await app.state.runtime.aclose()
                shutdown_telemetry()

    app = FastAPI(title="Atlas Knowledge", version="0.1.0", lifespan=lifespan)
    app.state.jobs = jobs
    if cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=cors_origins,
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )

    # 取请求头里的 traceparent：检索 span 挂在 atlas-server 那次调用之下
    trace_requests(app)
    # 身份请求头透传：本请求里调用户中心都带上（access/auth.py）
    app.add_middleware(IdentityHeadersMiddleware)

    drain.mount(app)

    app.include_router(datasets.router)
    app.include_router(search.router)
    app.include_router(sets.router)
    # 运营接口：租户的创建、删除，存储份额，系统参数，系统任务
    mount_ops(app, jobs)
    # 请求号、访问日志、指标、错误翻译
    install(
        app, legacy=legacy_detail, unavailable=(ResponseHandlingException, StorageNotConfigured)
    )
    # 每个请求从「没有租户」开始：由 verified_tenant 核对后进入
    app.add_middleware(TenantIsolation)
    return app
