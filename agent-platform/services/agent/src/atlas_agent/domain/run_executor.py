from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Protocol
from uuid import UUID

DispatchRun = Callable[[UUID], Awaitable[None]]


class RunExecutor(Protocol):
    async def dispatch(self, run_id: UUID) -> None: ...

    async def cancel(self, run_id: UUID) -> None: ...

    async def resume_if_ready(self, run_id: UUID) -> bool: ...

    async def decided(self, run_id: UUID, approval_id: UUID) -> None: ...

    async def shutdown(self) -> None: ...
