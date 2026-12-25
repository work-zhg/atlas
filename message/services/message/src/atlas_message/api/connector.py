from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from atlas_lifecycle import Drain
from atlas_notices import CatchUpReason, Signal
from atlas_servicekit import ServiceParams, install, watch_jobs
from atlas_tenancy import TenantScope
from fastapi import FastAPI

from ..errors import CATALOG
from ..notices import BOTS_CHANGED, WORK_READY
from ..settings import MessageSettings, get_settings
from ..wiring import Message

__all__ = ["create_connector_app"]

_CLEANUP_EVERY_S = 60.0


def create_connector_app(
    *, settings: MessageSettings | None = None, message: Message | None = None
) -> FastAPI:
    settings = settings or get_settings()
    drain = Drain()
    ms = message or Message(settings)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        with TenantScope.isolated():
            live = ServiceParams(settings, ms.config)
            await live.start()
            keeper, pumps = ms.keeper(), ms.pumps()

            async def bots_changed(_: Signal | CatchUpReason) -> None:
                keeper.wake()

            async def work_ready(_: Signal | CatchUpReason) -> None:
                for pump in pumps:
                    pump.wake()

            ms.notices.on(BOTS_CHANGED, bots_changed, catch_up=bots_changed)
            ms.notices.on(WORK_READY, work_ready, catch_up=work_ready)
            ms.notices.start()
            ms.jobs.register(ms.cleanup(), scope="instance", every=_CLEANUP_EVERY_S, jitter=20)
            ms.jobs.start()
            watch_jobs(ms.jobs)
            keeping = asyncio.create_task(keeper.run_forever(), name="links")
            pumping = [asyncio.create_task(p.run_forever(), name="pump") for p in pumps]

            async def hand_over() -> None:
                keeping.cancel()
                await asyncio.gather(keeping, return_exceptions=True)
                await keeper.stop()
                for pump in pumps:
                    pump.drain()

            stopping: list[asyncio.Task[None]] = []
            try:
                async with drain.running(
                    lambda: stopping.append(asyncio.ensure_future(hand_over()))
                ):
                    yield
            finally:
                await asyncio.gather(*stopping, *pumping, return_exceptions=True)
                await live.stop()
                await ms.aclose()

    app = FastAPI(title="Atlas Message Connector", version="0.1.0", lifespan=lifespan)
    app.state.message = ms
    drain.mount(app)
    install(app, catalog=CATALOG)
    return app
