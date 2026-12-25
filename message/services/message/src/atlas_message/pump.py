from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import Awaitable, Callable, Collection
from typing import Any
from uuid import UUID

from atlas_servicekit import Sessions
from atlas_tenancy import SystemReason, TenantScope

from .db.queue import claim
from .notices import WORK_READY

__all__ = ["Pump"]

logger = logging.getLogger(__name__)


class Pump:
    BATCH = 20
    LEASE_S = 60.0

    def __init__(
        self,
        sessions: Sessions,
        model: Any,
        key: Callable[[Any], UUID],
        handle: Callable[[UUID], Awaitable[None]],
        *,
        ready: str,
        unfinished: Collection[str],
        taken: str | None = None,
    ) -> None:
        self._sessions = sessions
        self._model = model
        self._key = key
        self._handle = handle
        self._ready = ready
        self._unfinished = unfinished
        self._taken = taken
        self._wake = asyncio.Event()
        self._stopping = False

    def wake(self) -> None:
        self._wake.set()

    def drain(self) -> None:
        self._stopping = True
        self._wake.set()

    async def run_forever(self) -> None:
        while not self._stopping:
            self._wake.clear()
            try:
                done = await self.round()
            except Exception:
                logger.exception("领 %s 时出错，稍后再来", self._model.__tablename__)
                done = 0
            if done == 0 and not self._stopping:
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(self._wake.wait(), WORK_READY.fallback_s)

    async def round(self) -> int:
        with TenantScope.system(SystemReason.SWEEP):
            async with self._sessions() as session:
                items = await claim(
                    session,
                    self._model,
                    self._key,
                    ready=self._ready,
                    unfinished=self._unfinished,
                    taken=self._taken,
                    lease_s=self.LEASE_S,
                    limit=self.BATCH,
                )
                await session.commit()
        # 逐个：每条属于不同的企业、不同的会话，各开各的事务
        await asyncio.gather(*(self._one(key, tenant) for key, tenant in items))
        return len(items)

    async def _one(self, key: UUID, tenant: UUID) -> None:
        with TenantScope.enter(tenant):
            try:
                await self._handle(key)
            except Exception:
                logger.exception("处理一条 %s 时出错：%s", self._model.__tablename__, key)
