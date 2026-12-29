from __future__ import annotations

import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Protocol

from ..catalog import SourceError, TaskDef
from ..errors import link_reason
from ..i18n import t
from ..release import Filled
from ..runs import FailureKind, Lease, PriorAttempt
from ..warehouse import Staging, WarehouseError, WarehouseErrorKind

__all__ = ["Progress", "TaskExecutor", "TaskFailure", "Work", "failure_of"]


class TaskFailure(Exception):
    def __init__(self, kind: FailureKind, message: str) -> None:
        super().__init__(message)
        self.kind = kind
        self.message = message


_WAREHOUSE = {
    WarehouseErrorKind.UNREACHABLE: FailureKind.TRANSIENT,
    WarehouseErrorKind.AUTH: FailureKind.CONFIG,
    WarehouseErrorKind.REJECTED: FailureKind.SQL,
}


def failure_of(exc: Exception) -> TaskFailure:
    if isinstance(exc, TaskFailure):
        return exc
    if isinstance(exc, WarehouseError):
        return TaskFailure(_WAREHOUSE[exc.kind], exc.message)
    if isinstance(exc, SourceError):
        kind = FailureKind.TRANSIENT if exc.retryable else FailureKind.CONFIG
        return TaskFailure(kind, exc.message)
    if isinstance(exc, OSError):
        return TaskFailure(FailureKind.TRANSIENT, t("run.interrupted", reason=link_reason(exc)))
    return TaskFailure(FailureKind.TRANSIENT, t("run.crashed", name=type(exc).__name__))


class Progress:
    def __init__(
        self,
        report: Callable[[int], Awaitable[None]],
        *,
        stall_after_s: float,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._report = report
        self._stall_after = stall_after_s
        self._clock = clock
        self._best = -1
        self._since = clock()

    async def saw(self, amount: int, *, rows_written: int, waiting_for: str) -> None:
        now = self._clock()
        if amount > self._best:
            self._best, self._since = amount, now
            await self._report(rows_written)
        elif now - self._since > self._stall_after:
            raise TaskFailure(
                FailureKind.STALLED,
                t("run.stalled", waiting_for=waiting_for, count=int((now - self._since) // 60)),
            )


@dataclass(frozen=True)
class Work:
    task: TaskDef
    lease: Lease
    staging: Staging
    progress: Progress


class TaskExecutor(Protocol):
    copies: bool

    async def takeover(self, work: Work, prior: PriorAttempt) -> Filled | None: ...

    async def fill(self, work: Work) -> Filled: ...
