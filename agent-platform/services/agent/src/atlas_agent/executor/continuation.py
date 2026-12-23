"""Run 执行器 · 续跑、接管与取消（c4-model/agent/code-executor-continuation.html）。

一段结束之后的三件事：

    续跑    挂起的 run 等的事都有结果了，CAS 放回排队，交给调用方在本实例抢锁。入口有三个
            （审批决定、子 run 结束时、自己挂起落库后），兜底任务补查用同一个；判据只有一套
            （WaitBarrier）
    接管    领到交接或租约过期的 run，跑之前收拾上一个实例留下的现场（TakeoverRecovery）；
            悬空的工具调用按 DanglingCallPolicy：可接续的重放，其余记「结果未知」
    取消    挂起中被取消的 run 没有进程，由这里落终态、放会话锁（CancelSettlement）

它不派发 run（派发与租约管），也不跑一段（一段的执行管）：放回排队之后由派发与租约
在本实例抢锁，依赖保持单向。
"""

from __future__ import annotations

import contextlib
import logging
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from typing import Any, Literal
from uuid import UUID

from atlas_engine.contracts.events import EventFactory, EventType, TraceEvent
from atlas_engine.contracts.messages import dangling_calls, unknown_results
from atlas_engine.runtime.tool_registry import TOOL_REGISTRY
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from atlas_agent.executor.segment_data import Segment

from ..approval import ApprovalService
from ..config import Settings
from ..db.models import Run, Thread
from ..redisx import shared_events_redis
from ..repositories.continuation import ContinuationQueries
from ..repositories.event_archive import EventArchive
from ..repositories.run import SUSPENDED_STATUSES, RunRepository
from ..repositories.run_queue import Candidate, RunQueue
from ..repositories.run_record import RunRecordRepository
from ..repositories.thread import ThreadRepository
from ..repositories.thread_context import ThreadContextRepository
from ..stream.relay import EventRelay

logger = logging.getLogger(__name__)

#: 不算「正文还在流」的事件 —— 接管时算要丢弃的正文用。思考结束（thinking.completed）也算在流：
#: 它和随后的正文属于同一次模型调用，接管后整次重做
_DELTAS = frozenset(
    {EventType.MESSAGE_DELTA, EventType.THINKING_DELTA, EventType.THINKING_COMPLETED}
)


def _utcnow() -> datetime:
    return datetime.now(UTC)


class DanglingCallPolicy:
    """检查点里有 tool_use、没有结果的调用怎么办（code-executor-continuation.html）。

    工具声明了可接续的（execute：沙箱的执行账本能按同一个调用接上还在跑的命令）用同一个
    tool_call_id 重放；其余的写一条「结果未知」交给模型判断，不盲目重放副作用。
    能不能接上是工具的属性，在工具注册表里声明（ToolDef.resumable）。
    """

    def __init__(self, is_resumable: Callable[[str], bool] = TOOL_REGISTRY.resumable) -> None:
        self._resumable = is_resumable

    def resolve(self, tool_name: str) -> Literal["replay", "unknown"]:
        return "replay" if self._resumable(tool_name) else "unknown"


@dataclass(frozen=True)
class Recovery:
    """接管时收拾现场的结果：发给前端的 run.resumed，和要用同一个调用重放的悬空调用。"""

    event: TraceEvent
    replays: tuple[str, ...] = ()

    def apply(self, segment: Segment) -> Segment:
        """把重放交给图：登记成在等、结果已到（reason=replay），图入口不会把它们补成「被取消」，
        模型调用前直接去 tools 用同一个调用执行（contracts/suspension.py）。

        ★ 本来就在等的（比如审批已批、执行到一半）不改：续跑照常执行它，效果一样。
        """
        waits = dict(segment.waiting_on)
        decisions = dict(segment.decisions)
        for call_id in self.replays:
            if call_id not in waits:
                waits[call_id] = {"reason": "replay", "token": call_id}
                decisions[call_id] = {"status": "replay"}
        return replace(segment, start_seq=self.event.seq, waiting_on=waits, decisions=decisions)


class WaitBarrier:
    """续跑条件：waiting_on 里每一项都有结果。"""

    async def settled(self, session: AsyncSession, run: Run) -> bool:
        """这个 run 等的东西都有结果了吗 —— 续跑的 barrier。

        ★ 按 reason 分派，不是一套判据打天下：

            subagent    子 run 进终态
            approval    approval 行被决策（approved / rejected / expired）
            replay      接管时要用同一个调用重放的悬空调用：不等任何东西

          用 SubAgent 那套去判审批的话，barrier 会**立刻满足**（审批挂起时没有子
          run），于是续跑 → 又挂起 → 再续跑，死循环。这是 run.waiting_on
          那一列存在的全部理由（迁移 0012）。

        ★ 等待项是 {tool_call_id: {reason, token}}（contracts/suspension.py）。没有等待项
          的挂起（旧格式的数组）一律不续跑，用户可以取消它。CLI 在线等权限不是挂起，
          它是 running + awaiting_user，根本走不到这里。
        """
        waits = run.waiting_on if isinstance(run.waiting_on, dict) else {}
        if not waits:
            return False

        tokens: dict[Any, list[str]] = {}
        for wait in waits.values():
            item = wait or {}
            tokens.setdefault(item.get("reason"), []).append(str(item.get("token") or ""))
        if unknown := tokens.keys() - {"approval", "subagent", "replay"}:
            # 不认识的 reason —— 不敢续跑（可能永远等不到），也不敢判死。
            # 记一条日志让它被发现，而不是静默卡住。
            logger.warning("run %s 的 waiting_on 里有未知 reason：%r", run.run_uuid, unknown)
            return False
        # replay（接管时要重放的调用）不等任何东西
        if waiting := tokens.get("approval"):
            # ★ 记录丢了算「已结清」，不是「继续等」：等一个不存在的审批 = run 永久
            #   挂起、会话一直被锁。续跑时按门禁故障告诉模型（SegmentLoader）。
            results = await ApprovalService(session).results(waiting)
            if any(r["status"] == "pending" for r in results.values()):
                return False
        if "subagent" in tokens:
            return not await ContinuationQueries(session).has_unfinished_children(run.run_uuid)
        return True


class TakeoverRecovery:
    """接管时收拾现场，和第一个检查点在同一个事务里做。"""

    def __init__(self, instance: str) -> None:
        #: 租约的 owner：第一条写是租约围栏
        self._instance = instance
        self._dangling = DanglingCallPolicy()

    async def recover(
        self,
        session: AsyncSession,
        run: Run,
        thread: Thread,
        relay: EventRelay,
        takeover: str,
    ) -> Recovery:
        """接管一个中途换手的 run（横向扩展设计 §5）：把上一个实例留下的现场收拾好。

            补归档    检查点之后发布到 Redis、还没归档的事件（流里有、库里没有的序号）
            续序号    run 内 seq 从上一个实例实际发到的地方接着数，不重号
            悬空调用  检查点里有 tool_use、没有结果的调用 → DanglingCallPolicy：可接续的
                      交给这一段用同一个调用重放，其余补「结果未知」（不盲目重放副作用）
            丢正文    最后一次模型调用已流出、没落库的正文字数 → 前端据此丢掉（会重做）

        返回 run.resumed 和要重放的调用。与检查点同一个事务里做，第一条写是围栏：租约若已
        不在本实例就整个回滚。
        """
        archive = EventArchive(session)
        stream_thread_id = thread.stream_thread_id
        lost = await relay.run_events_after(stream_thread_id, run.run_uuid, after_seq=run.last_seq)
        top = max([run.last_seq, *(e.seq for e in lost)])
        await RunRecordRepository(session).checkpoint(
            run.run_uuid, owner=self._instance, last_seq=top
        )
        archived = await archive.archived_thread_seqs(run.run_uuid, [e.thread_seq for e in lost])
        await archive.archive_events(
            [e for e in lost if e.thread_seq not in archived], thread_id=stream_thread_id
        )
        # acp 的 message 表里没有 tool_use（工具在 Pod 里），这一步对它天然是空操作
        context = await ThreadContextRepository(session).get(thread.thread_uuid)
        rows = await RunRepository(session).history(
            thread.thread_uuid, after=context.summary_upto if context is not None else None
        )
        replays: list[str] = []
        unknown: list[str] = []
        for call_id, name in dangling_calls(rows):
            (replays if self._dangling.resolve(name) == "replay" else unknown).append(call_id)
        if unknown:
            await ThreadRepository(session).add_messages(
                thread_id=thread.thread_uuid,
                messages=[unknown_results(unknown)],
                run_id=run.run_uuid,
            )
            logger.warning("run %s 接管：%d 个工具调用结果未知", run.run_uuid, len(unknown))
        if replays:
            logger.info("run %s 接管：%d 个工具调用用同一个调用重放", run.run_uuid, len(replays))
        base_depth = run.depth
        event = EventFactory(run.run_uuid, _utcnow, start_seq=top, base_depth=base_depth).make(
            EventType.RUN_RESUMED,
            {
                "reason": takeover,
                "discard_chars": self.discarded_chars(lost, base_depth),
                "discard_thinking": self.discarded_thinking(lost, base_depth),
                "takeovers": run.takeovers,
            },
        )
        return Recovery(event=event, replays=tuple(replays))

    @staticmethod
    def discarded_chars(events: list[TraceEvent], depth: int) -> int:
        """接管时要丢弃的正文：最后一个非 delta 事件之后流出的那段（没落库，会重做）。"""
        chars = 0
        for event in events:
            if event.type not in _DELTAS:
                chars = 0
            elif event.type is EventType.MESSAGE_DELTA and event.depth == depth:
                chars += len(str(event.data.get("text") or ""))
        return chars

    @staticmethod
    def discarded_thinking(events: list[TraceEvent], depth: int) -> int:
        """接管时要丢弃的思考块数：同上，那次模型调用重做时思考也会再来一遍，不丢就出现两块。"""
        blocks: set[Any] = set()
        for event in events:
            if event.type not in _DELTAS:
                blocks = set()
            elif event.type is not EventType.MESSAGE_DELTA and event.depth == depth:
                blocks.add(event.data.get("block"))
        return len(blocks)


class CancelSettlement:
    """挂起或排队中被取消的 run 由这里收尾：没有进程在跑，不收就一直躺着，会话锁也不放。"""

    def __init__(self, sessionmaker: async_sessionmaker[AsyncSession], settings: Settings) -> None:
        self._sessionmaker = sessionmaker
        self._settings = settings

    async def settle(self, run_id: UUID) -> None:
        """把一个在等待中被取消的 run 收干净：落终态、发事件、放锁。

        ★ 这条收尾路径是 suspend 独有的。别处的取消都发生在**有进程在跑**
          的时候（runner 的循环自己发 run.cancelled 然后走正常收尾），而这里
          没有任何进程 —— 不自己收的话 run 会一直躺在 suspended，会话锁也
          一直不放。
        """
        relay = EventRelay(shared_events_redis(), ttl_s=self._settings.run_events_ttl_s)
        async with self._sessionmaker() as session:
            # ★ 先锁住、再判状态：取消与续跑可能同时到（取消请求读到 suspended 的同时，子 run
            #   跑完把它放回了排队、甚至已被领走）。已被领走的不收 —— 那时有进程在跑，它会看到
            #   取消位自己收尾；这里再写一次终态、放一次锁，就是同一个 run 收两次尾
            run = await RunRecordRepository(session).lock_unclaimed(run_id)
            if run is None:
                return
            thread = await ThreadRepository(session).by_id(run.thread_uuid)
            if thread is None:
                return
            stream_thread_id = thread.stream_thread_id
            archive = EventArchive(session)

            event = EventFactory(
                run_id,
                _utcnow,
                start_seq=run.last_seq,
                base_depth=run.depth,
            ).make(EventType.RUN_CANCELLED, {"partial_text_len": 0})
            # 序号在落库前盖好，与一段收尾同一条纪律
            event = event.stamped(
                await relay.next_thread_seq(
                    stream_thread_id,
                    floor=await archive.thread_seq_floor(stream_thread_id),
                )
            )
            await RunRecordRepository(session).finish(
                run_id,
                status="cancelled",
                last_seq=event.seq,
                usage={},  # 累加语义下空字典 = 不动账
            )
            # 还挂着的审批一并作废：弹窗随之消失
            await ApprovalService(session).expire_run(run_id)
            await archive.archive_events([event], thread_id=stream_thread_id)
            await session.commit()
            thread_id = run.thread_uuid

        await relay.emit(event, thread_id=stream_thread_id)
        with contextlib.suppress(Exception):
            await relay.clear_cancel(run_id)
            await relay.release_thread_lock(thread_id, owner=run_id)


class Continuation:
    """一段结束之后怎么接着跑：续跑、接管时收拾现场、挂起中取消的收尾。"""

    def __init__(
        self,
        sessionmaker: async_sessionmaker[AsyncSession],
        settings: Settings,
        *,
        instance: str,
    ) -> None:
        self._sessionmaker = sessionmaker
        self._barrier = WaitBarrier()
        self.takeover = TakeoverRecovery(instance)
        self.cancellation = CancelSettlement(sessionmaker, settings)

    # ------------------------------------------------------------------ 续跑

    async def resume_if_ready(self, run_id: UUID) -> bool:
        """等的东西都到了就把这个 suspended 的 run 放回排队。返回是否放回去了 ——
        放回去了，调用方随即在本实例抢锁。

        ★ 几个调用点，同一套判据：审批决定时、子 run 跑完时、父自己挂起落库后（关竞态
          窗口）、兜底任务补查时。做成一个方法是因为漏掉任何一个都会让 run 永久卡在
          suspended，而那是最难发现的故障形态 —— 没有报错、没有事件，只是一个永远转圈的界面。

        ★ CAS 在 RunQueue.requeue 里。几个子 run 同时结束时它们都会走到这，
          只有一个能放回去。
        """
        async with self._sessionmaker() as session:
            run = await RunRepository(session).get(run_id)
            if run is None or run.status not in SUSPENDED_STATUSES:
                return False
            if not await self._barrier.settled(session, run):
                return False
            if not await RunQueue(session).requeue(run_id):
                return False  # 别人抢到了
            await session.commit()

        # ★ 用户在等待期间点了取消 —— 别再装一次图、起一次任务去发现这件事。
        #   续跑段的 runner 循环当然也会检查取消位，但那要等到第一次 astream
        #   迭代，中间白装配一次图（MCP 解析、对象存储连接、模型构造）。
        if await self.cancel_requested(run_id):
            logger.info("run %s 在等待期间被取消，不再续跑", run_id)
            await self.cancellation.settle(run_id)
            return False

        logger.info("run %s 等的都有结果了，续跑", run_id)
        return True

    async def suspended_candidates(self, *, after_id: int, limit: int) -> list[Candidate]:
        """给兜底任务的挂起候选：SQL 先滤掉还有待决审批、还有没结束子 run 的。

        兜底任务拿到后逐个 resume_if_ready，放回去了就抢锁。不判超时：审批只由人决定，
        等多久都不替用户按拒绝处理；兜底只补丢掉的续跑信号，不催促。
        """
        async with self._sessionmaker() as session:
            return await ContinuationQueries(session).suspended_candidates(
                after_id=after_id, limit=limit
            )

    # ------------------------------------------------------------------ 取消

    async def cancel_requested(self, run_id: UUID) -> bool:
        return await EventRelay(shared_events_redis()).is_cancelled(run_id)
