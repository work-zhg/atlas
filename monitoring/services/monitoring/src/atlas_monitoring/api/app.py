"""监控告警服务：运营接口（/ops/v1，运营中心签名）和 Alertmanager 转告警的入口（/internal/alerts）。

没有给浏览器直接用的接口，不经 API 网关：页面是监控告警的运营应用（monitoring/ops-web），接口经
运营中心转发，人的登录、权限在那里判。

★ 没有企业的创建、删除（和设备网关一样只挂系统参数、系统任务）：这里没有一张表按企业分。
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from atlas_appconfig import ConfigRoutes, ConfigScope
from atlas_jobs import JobRoutes
from atlas_lifecycle import Drain
from atlas_opsapi import PREFIX, OpsGuard
from atlas_opsapi.job_board import DatabaseJobBoard
from atlas_servicekit import ServiceParams, install, watch_jobs
from fastapi import APIRouter, FastAPI

from ..errors import CATALOG
from ..settings import MonitoringSettings, get_settings
from ..wiring import Monitoring
from .alerts import AlertRoutes
from .channels import ChannelRoutes
from .configs import ConfigureRoutes
from .hooks import AlertHook

__all__ = ["create_app"]


def create_app(
    *, settings: MonitoringSettings | None = None, monitoring: Monitoring | None = None
) -> FastAPI:
    """monitoring 可注入（测试）。"""
    settings = settings or get_settings()
    drain = Drain()
    m = monitoring or Monitoring.build(settings)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        await m.config.register()
        # settings.py 的 param 字段：读库里的值，之后跟着运营中心的修改刷新
        live = ServiceParams(settings, m.config)
        await live.start()
        await m.channels.ensure_fixed()
        m.export()
        m.register_jobs()
        m.jobs.start()
        watch_jobs(m.jobs)
        try:
            async with drain.running():
                yield
        finally:
            await live.stop()
            m.withdraw()
            await m.aclose()

    app = FastAPI(title="Atlas Monitoring", version="0.1.0", lifespan=lifespan)
    drain.mount(app)

    guard = OpsGuard(settings.ops_api_key.get_secret_value() if settings.ops_api_key else None)
    ops = APIRouter(prefix=PREFIX, tags=["ops"])
    ops.include_router(
        ConfigRoutes(m.config, guard, scope=ConfigScope.SYSTEM, prefix="/configs").router
    )
    m.jobs.share(DatabaseJobBoard(m.sessions))
    ops.include_router(JobRoutes(m.jobs, guard, prefix="/jobs").router)
    app.state.ops_guard = guard
    ops.include_router(ConfigureRoutes(m).router)
    ops.include_router(AlertRoutes(m).router)
    ops.include_router(ChannelRoutes(m).router)
    app.include_router(ops)
    app.include_router(AlertHook(m.alerts, settings.alert_token).router)

    # 请求号、访问日志、指标、错误翻译
    install(app, catalog=CATALOG)
    return app
