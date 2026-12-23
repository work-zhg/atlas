"""TaskExecutor：把一个任务的一天算进临时块。加一种任务只加一个实现。"""

from __future__ import annotations

import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Protocol

from ..catalog import SourceError, TaskInfo
from ..release import Filled
from ..runs import FailureKind, Lease, PriorAttempt
from ..warehouse import Staging, WarehouseError, WarehouseErrorKind

__all__ = ["Progress", "TaskExecutor", "TaskFailure", "Work", "failure_of"]


class TaskFailure(Exception):
    """这次没做成。kind 决定重不重试。"""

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
    """各处抛出来的错归成一种失败。"""
    if isinstance(exc, TaskFailure):
        return exc
    if isinstance(exc, WarehouseError):
        return TaskFailure(_WAREHOUSE[exc.kind], exc.message)
    if isinstance(exc, SourceError):
        kind = FailureKind.TRANSIENT if exc.retryable else FailureKind.CONFIG
        return TaskFailure(kind, exc.message)
    # 没想到的：当成抖动重试几次，还不行就停下等人看
    return TaskFailure(FailureKind.TRANSIENT, f"{type(exc).__name__}: {exc}")


class Progress:
    """有没有进展。数还在涨就一直等，不设总时长上限；一直不涨，判为卡住。"""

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
        """amount：只增不减的一个数（写了多少行、扫了多少行）。waiting_for：卡住时说给人看的。"""
        now = self._clock()
        if amount > self._best:
            self._best, self._since = amount, now
            await self._report(rows_written)
        elif now - self._since > self._stall_after:
            raise TaskFailure(
                FailureKind.STALLED,
                f"{waiting_for}，{int((now - self._since) // 60)} 分钟没有进展",
            )


@dataclass(frozen=True)
class Work:
    """要做的一件：哪个任务、哪一天、写进哪个临时块。"""

    task: TaskInfo
    lease: Lease
    staging: Staging
    progress: Progress


class TaskExecutor(Protocol):
    #: 从业务库搬来的，还是算出来的：检查不过要不要重搬一次
    copies: bool

    async def takeover(self, work: Work, prior: PriorAttempt) -> Filled | None:
        """接着等上一次留下的，做完了返回结果；要从头再来返回 None（先把它停掉）。"""

    async def fill(self, work: Work) -> Filled: ...
