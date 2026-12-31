from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Final
from uuid import UUID

from atlas_dataviews import ViewsBusy

from ..connections import Busy, QuerySlots
from ..params import Params

__all__ = ["METRICS_SLOT", "ViewGate"]

VIEWS_SLOT: Final = "views"
METRICS_SLOT: Final = "metrics"


class ViewGate:
    def __init__(self, slots: QuerySlots, params: Callable[[], Awaitable[Params]]) -> None:
        self._slots = slots
        self._params = params

    @asynccontextmanager
    async def hold(self, tenant: UUID) -> AsyncIterator[None]:
        limits = await self._params()
        try:
            slot = await self._slots.acquire(
                tenant, VIEWS_SLOT, limits.default_concurrency, wait_s=limits.slot_wait_s
            )
        except Busy as exc:
            raise ViewsBusy() from exc
        async with slot:
            yield
