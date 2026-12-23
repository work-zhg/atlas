"""ThreadSerial：同一会话同时只做一件事 —— 一个没结束的 run，或一次手动压缩
（c4-model/agent/conversation/code-conversation-run.html）。

★ 权威判据在 **DB**：这个会话上还有没有没跑完的 run。Redis 锁退到第二位，只防
  「两个请求同时查到没有」。
  为什么不只靠锁：一个 run 可以在委派处挂起等上一小时，挂起期间**没有进程**替它续租，锁按 TTL
  到期，第二个 run 就能进来与它交错写同一个 thread。把 TTL 调到覆盖最长等待也不行：进程被杀时
  锁要空悬那么久。DB 里的 run 状态不会过期，也不依赖谁还活着。
★ 锁的 TTL = run 的租约时长（横向扩展设计 §4.4）：领到 run 的执行器每次续租顺带续它；持有者
  死了，锁在一个租约周期内过期。排队期间没人续也无妨：DB 照样拦着。
"""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import AsyncIterator
from uuid import UUID, uuid4

from ..errors import ThreadLocked
from ..repositories.run import RunRepository
from ..stream.relay import EventRelay

__all__ = ["ThreadSerial"]


class ThreadSerial:
    def __init__(self, runs: RunRepository, relay: EventRelay, *, lease_s: float) -> None:
        self._runs = runs
        self._relay = relay
        self._ttl_s = max(int(lease_s), 1)

    async def occupy(self, thread_id: UUID, *, owner: UUID) -> None:
        """占住会话；已经有人占着就抛 ThreadLocked。owner = run_id：释放时只删自己的锁。"""
        busy = "该会话已有正在运行的 run，请等待其结束或先取消"
        if (active := await self._runs.active_run_of(thread_id)) is not None:
            raise ThreadLocked(busy, thread_id=str(thread_id), run_id=str(active))
        if not await self._relay.acquire_thread_lock(thread_id, owner=owner, ttl_s=self._ttl_s):
            raise ThreadLocked(busy, thread_id=str(thread_id))

    async def release(self, thread_id: UUID, *, owner: UUID) -> None:
        await self._relay.release_thread_lock(thread_id, owner=owner)

    @contextlib.asynccontextmanager
    async def hold(self, thread_id: UUID) -> AsyncIterator[None]:
        """占住会话做一件不是 run 的事（手动压缩）：没有执行器替它续锁，这里自己续，做完就放。"""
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
