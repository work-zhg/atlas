"""Background：响应已经发出去、但还要做完的小事（记花费、释放并发格、换新缓存）。

★ asyncio 只弱引用任务：不存着，做到一半就可能被回收。
★ 停机时要先等它们做完，再关数据库和 Redis：不等，最后几笔就丢了。
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Coroutine
from typing import Any

__all__ = ["Background"]

logger = logging.getLogger(__name__)

#: 停机时最多等多久。都是几十毫秒的小事，等不到说明下游不通
SETTLE_S = 10.0


class Background:
    """一个进程一份。停机时在关掉数据库、Redis 之前 settle()。"""

    def __init__(self) -> None:
        self._tasks: set[asyncio.Task[Any]] = set()

    def __len__(self) -> int:
        return len(self._tasks)

    def spawn(self, work: Coroutine[Any, Any, Any], *, name: str) -> None:
        """不等它。失败记日志：没有人会来取结果。"""
        task = asyncio.get_running_loop().create_task(work, name=name)
        self._tasks.add(task)
        task.add_done_callback(self._done)

    def _done(self, task: asyncio.Task[Any]) -> None:
        self._tasks.discard(task)
        if not task.cancelled() and (error := task.exception()) is not None:
            logger.error("后台任务「%s」失败", task.get_name(), exc_info=error)

    async def settle(self, timeout_s: float = SETTLE_S) -> None:
        """等手上的都做完（做的过程中新起的也算）；到时间还没完的取消掉、记下是哪些。"""
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout_s
        while self._tasks and (left := deadline - loop.time()) > 0:
            await asyncio.wait(self._tasks, timeout=left)
        if not self._tasks:
            return
        stuck = list(self._tasks)
        logger.error("停机时没做完，放弃：%s", "、".join(sorted(t.get_name() for t in stuck)))
        for task in stuck:
            task.cancel()
        await asyncio.wait(stuck)
