"""ThreadStream：一条会话的事件流（SSE）（c4-model/agent/conversation/code-conversation-run.html）。

★ 订阅单位是会话而不是 run：run 流不含子 run 的事件，委派挂起期间它什么都收不到。
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from uuid import UUID

from atlas_engine.contracts.events import TraceEvent
from sqlalchemy.ext.asyncio import AsyncSession

from ..errors import NotFound
from ..repositories.event_archive import EventArchive
from ..repositories.thread import ThreadRepository
from ..settings import Settings
from ..stream.gate import StreamGate
from ..stream.relay import EventRelay, event_from_row

__all__ = ["ThreadStream"]


class ThreadStream:
    def __init__(
        self, session: AsyncSession, relay: EventRelay, settings: Settings, gate: StreamGate
    ) -> None:
        """relay 用阻塞读专用的客户端（redisx.RedisComponent.event_streams）：挂着的流再多也
        占不光短命令的连接。"""
        self._session = session
        self._threads = ThreadRepository(session)
        self._events = EventArchive(session)
        self._relay = relay
        self._settings = settings
        self._gate = gate

    async def open(self, thread_id: UUID, *, after_seq: int | None) -> AsyncIterator[str]:
        """打开一条**会话**流：先确认会话在、名额够，读完归档段，再返回产出 SSE 帧的生成器。id 写
        `thread_seq`。

        与按 run 订阅的 `stream` 有三处本质差别：

        ① **永不自动结束。** 会话流跟着会话活一辈子 —— 一轮跑完后面还有下
           一轮，中间还夹着挂起等待。终态事件不再是关闭信号，关闭的唯一理由
           是客户端断开。这也是子 run 的过程（含审批弹窗）能被看见的前提：
           父 run 挂起时父流不产出事件，但会话流还在。

        ② **归档与 Redis 接力。** Redis 的流有 maxlen 裁剪，而这条流可以很长
           —— 早期事件只在 Postgres 里。所以先读归档补到游标，再从 Redis 续，
           两段按 thread_seq 接上。

        ③ **首连要限量。** after_seq 为 None（首次订阅，没有游标）时只回放
           最近 N 条。一条会话可以有几百轮，从 0 开始回放会把前端灌死 ——
           这是 thread 流相对 run 流新增的风险，run 流天然只有一轮的量。

        ★ DB 访问全在这个协程里做完，随后立刻 `session.close()`；返回的生成器只读
          Redis。SSE 可以挂数小时，不主动还的话每个观看者占死一条连接（pool 20 条，
          约 20 个并发观看就让**所有** HTTP 请求排队）。
        ★ 必须在返回 StreamingResponse **之前** await：请求的 session 在路由函数返回
          时就提交并关闭（deps.SessionDep 是函数作用域），生成器跑起来时它已经不在了。
        """
        if await self._threads.get(thread_id) is None:
            raise NotFound(f"会话 {thread_id} 不存在", thread_id=str(thread_id))
        # 满了、在停机就在这里拒：响应还没开始，才能是 503 + Retry-After（main.py 的异常处理器）
        self._gate.admit()
        cursor = (
            after_seq
            if after_seq is not None
            else await self._events.thread_seq_window_floor(
                thread_id, keep=self._settings.sse_thread_replay_events
            )
        )

        # 归档段：一次取完（有 limit 兜底），随后连接就能还掉
        archived = [
            event_from_row(
                run_id=row.run_uuid,
                seq=row.seq,
                thread_seq=row.thread_seq,
                ts=row.ts,
                type_=row.type,
                depth=row.depth,
                data=row.data,
            )
            for row in await self._events.archived_thread_events(thread_id, after_seq=cursor)
        ]
        await self._session.close()
        return self._gate.guard(self._frames(thread_id, archived, cursor))

    async def _frames(
        self, thread_id: UUID, archived: list[TraceEvent], cursor: int
    ) -> AsyncIterator[str]:
        """先吐归档段，再从 Redis 接着跟。"""
        for event in archived:
            yield event.to_sse(thread_cursor=True)
            cursor = max(cursor, event.thread_seq)

        # Redis 段：从归档的末尾接上。
        # ★ 归档读完与 Redis 开始读之间的新事件不会丢 —— tail_thread 从流的
        #   头部 XRANGE 起，按 thread_seq 过滤，缺口由游标本身兜住。
        block_ms = self._settings.sse_heartbeat_s * 1000
        async for item in self._relay.tail_thread(thread_id, after_seq=cursor, block_ms=block_ms):
            if item is None:
                yield ": ping\n\n"  # 防中间层判定空闲断连（§10.3）
                continue
            yield item.to_sse(thread_cursor=True)
