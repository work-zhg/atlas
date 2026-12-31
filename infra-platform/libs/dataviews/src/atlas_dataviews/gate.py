from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from typing import Protocol
from uuid import UUID

from .errors import ViewsBusy

__all__ = ["Gate", "LocalGate"]


class Gate(Protocol):
    def hold(self, tenant: UUID) -> AbstractAsyncContextManager[None]: ...


class LocalGate:
    def __init__(
        self,
        *,
        total: Callable[[], int],
        each: Callable[[], int],
        wait_s: Callable[[], float],
    ) -> None:
        self._total = total
        self._each = each
        self._wait_s = wait_s
        self._running: dict[UUID, int] = {}
        self._freed = asyncio.Condition()

    @asynccontextmanager
    async def hold(self, tenant: UUID) -> AsyncIterator[None]:
        try:
            async with asyncio.timeout(self._wait_s()), self._freed:
                await self._freed.wait_for(lambda: self._free(tenant))
                self._running[tenant] = self._running.get(tenant, 0) + 1
        except TimeoutError as exc:
            raise ViewsBusy() from exc
        try:
            yield
        finally:
            await asyncio.shield(self._leave(tenant))

    def _free(self, tenant: UUID) -> bool:
        if self._running.get(tenant, 0) >= self._each():
            return False
        return sum(self._running.values()) < self._total()

    async def _leave(self, tenant: UUID) -> None:
        async with self._freed:
            left = self._running.pop(tenant) - 1
            if left:
                self._running[tenant] = left
            self._freed.notify_all()
