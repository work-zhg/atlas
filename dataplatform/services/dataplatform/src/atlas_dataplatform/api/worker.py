"""执行器进程：没有业务接口，HTTP 只有探针。停机时先不领新的，手上的等一会儿，等不完就交还。"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from atlas_kube import KubeApi, KubeNamespace
from atlas_lifecycle import Drain
from atlas_servicekit import ServiceParams, install, watch_jobs
from fastapi import FastAPI

from ..errors import CATALOG
from ..settings import PlatformSettings, get_settings
from ..wiring import DataPlatform

__all__ = ["create_worker_app"]

#: 停机时手上的活等多久：短的跑完，长的交还给别的执行器（同步 Pod 不受影响，接着跑）
GRACE_S = 15.0


def create_worker_app(
    *,
    settings: PlatformSettings | None = None,
    platform: DataPlatform | None = None,
    kube: KubeNamespace | None = None,
) -> FastAPI:
    """platform、kube 可注入（测试）。"""
    settings = settings or get_settings()
    drain = Drain()
    dp = platform or DataPlatform.build(settings)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        live = ServiceParams(settings, dp.config)
        await live.start()
        kube_client = kube or KubeApi.in_cluster().namespace(settings.sync_namespace)
        worker = dp.worker(kube_client)
        dp.register_worker_jobs(kube_client)
        dp.jobs.start()
        watch_jobs(dp.jobs)
        loop = asyncio.create_task(worker.run_forever())
        stopping: list[asyncio.Task[None]] = []
        try:
            # 信号一到就开始交接，不等 HTTP 收尾
            async with drain.running(
                lambda: stopping.append(asyncio.ensure_future(worker.drain(GRACE_S)))
            ):
                yield
        finally:
            await asyncio.gather(*stopping, loop, return_exceptions=True)
            await live.stop()
            await dp.aclose()
            await kube_client.aclose()

    app = FastAPI(title="Atlas Data Platform Worker", version="0.1.0", lifespan=lifespan)
    app.state.platform = dp
    drain.mount(app)
    install(app, catalog=CATALOG)
    return app
