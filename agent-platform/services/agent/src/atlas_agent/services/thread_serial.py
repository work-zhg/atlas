from __future__ import annotations

import asyncio
import contextlib
from collections.abc import AsyncIterator
from uuid import UUID, uuid4

from ..errors import ThreadLocked
from ..i18n import t
from ..repositories.run import RunRepository
from ..stream.relay import EventRelay

__all__ = ["ThreadSerial"]


class ThreadSerial:
    def __init__(self, runs: RunRepository, relay: EventRelay, *, lease_s: float) -> None:
        self._runs = runs
        self._relay = relay
        self._ttl_s = max(int(lease_s), 1)

    async def occupy(self, thread_id: UUID, *, owner: UUID) -> None:
        busy = t("chat.busy")
        if (active := await self._runs.active_run_of(thread_id)) is not None:
            raise ThreadLocked(busy, thread_id=str(thread_id), run_id=str(active))
        if not await self._relay.acquire_thread_lock(thread_id, owner=owner, ttl_s=self._ttl_s):
            raise ThreadLocked(busy, thread_id=str(thread_id))

    async def release(self, thread_id: UUID, *, owner: UUID) -> None:
        await self._relay.release_thread_lock(thread_id, owner=owner)

    @contextlib.asynccontextmanager
    async def hold(self, thread_id: UUID) -> AsyncIterator[None]:
        owner = uuid4()
        await self.occupy(thread_id, owner=owner)
        keeper = asyncio.create_task(self._keep(thread_id, owner))
        try:
            yield
        finally:
            keeper.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await keeper
            await self.release(thread_id, owner=owner)

    async def _keep(self, thread_id: UUID, owner: UUID) -> None:
        while True:
            await asyncio.sleep(self._ttl_s / 3)
            await self._relay.renew_thread_locks({thread_id: owner}, ttl_s=self._ttl_s)
