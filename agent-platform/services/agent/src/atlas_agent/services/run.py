"""Run 服务：创建、查询、取消（文档 §10 / §11.3）。事件流在 thread_stream.py。

创建与订阅刻意拆成两个请求：
  POST /threads/{id}/runs    → 立刻返回 run_id
  GET  /threads/{id}/events  → SSE，可带 Last-Event-ID 重连
一次性响应流扛不住刷新页面、切后台、网络抖动、多标签页这几件事（§10.1）。

★ 订阅单位是**会话**而不是 run（doc/detail/suspension.html §04）：一条流带着
  该会话下所有 run 的事件，含子智能体的。按 run 订阅在委派挂起期间是瞎的 ——
  父 run 挂起后父流不再产出任何事件，而子 run 的审批请求正发生在那段时间里。
"""

from __future__ import annotations

import logging
from uuid import UUID, uuid4

from atlas_redis import RedisClient
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth.subject import AuthSubjectPolicy
from ..db.models import Run
from ..domain.run_executor import RunExecutor
from ..errors import Conflict, InvalidApprovalMode, InvalidModelChoice, NotFound
from ..repositories.agent import AgentRepository
from ..repositories.continuation import ContinuationQueries
from ..repositories.event_archive import EventArchive
from ..repositories.run import RunRepository
from ..repositories.thread import ThreadRepository
from ..schemas.run import RunAccepted, RunCreate, RunOut, RunTraceOut
from ..settings import Settings
from ..stream.relay import EventRelay, event_from_row
from .thread_serial import ThreadSerial

logger = logging.getLogger(__name__)

_TERMINAL_STATUSES = {"succeeded", "failed", "cancelled", "interrupted"}


def _to_out(run: Run) -> RunOut:
    return RunOut(
        id=run.run_uuid,
        thread_id=run.thread_uuid,
        parent_run_id=run.parent_run_uuid,
        status=run.status,  # type: ignore[arg-type]
        awaiting_user=run.awaiting_user,
        error_kind=run.error_kind,
        error_message=run.error_message,
        last_seq=run.last_seq,
        input_tokens=run.input_tokens,
        output_tokens=run.output_tokens,
        cache_read_tokens=run.cache_read_tokens,
        thinking_tokens=run.thinking_tokens,
        total_tokens=run.total_tokens,
        step_count=run.step_count,
        started_at=run.started_at,
        finished_at=run.finished_at,
        created_at=run.created_at,
    )


class RunService:
    def __init__(
        self,
        session: AsyncSession,
        redis: RedisClient,
        settings: Settings,
        executor: RunExecutor,
    ) -> None:
        """redis：事件中继那一份（redisx.RedisComponent.events），这里只经中继用。"""
        self._session = session
        self._executor = executor
        self._runs = RunRepository(session)
        self._events = EventArchive(session)
        self._continuation = ContinuationQueries(session)
        self._threads = ThreadRepository(session)
        self._agents = AgentRepository(session)
        self._relay = EventRelay(redis, ttl_s=settings.run_events_ttl_s)
        self._serial = ThreadSerial(self._runs, self._relay, lease_s=settings.run_lease_s)

    # ------------------------------------------------------------------ 创建

    async def create(
        self,
        thread_id: UUID,
        payload: RunCreate,
        *,
        idempotency_key: str | None,
        initiator: UUID | None = None,
        auth_uid: UUID | None = None,
        agent_version_id: UUID | None = None,
    ) -> RunAccepted:
        """agent_version_id：这一轮用哪份配置。不给 = 智能体的当前版本；调试预览给草稿的快照。"""
        if idempotency_key:
            existing = await self._relay.lookup_idempotency(idempotency_key)
            if existing is not None:
                run = await self._runs.get(existing)
                if run is not None:
                    # 移动端抖动导致的重复提交不该变成两条消息、跑两次
                    return RunAccepted(
                        run_id=run.run_uuid,
                        message_id=UUID(int=0),
                        status=run.status,  # type: ignore[arg-type]
                    )

        found = await self._threads.get(thread_id)
        if found is None:
            raise NotFound(f"会话 {thread_id} 不存在", thread_id=str(thread_id))
        thread, agent = found

        agent_row = await self._agents.get(agent.agent_uuid)
        if agent_row is None or agent_row[0].current_version_uuid is None:
            raise NotFound(f"智能体 {agent.agent_uuid} 无可用版本", agent_id=str(agent.agent_uuid))
        version = agent_row[1]
        if agent_version_id is not None and agent_version_id != version.agent_version_uuid:
            override = await self._agents.version(agent_version_id)
            if override is None or override.agent_uuid != agent.agent_uuid:
                raise NotFound("配置版本不存在", agent_version_id=str(agent_version_id))
            version = override
        auth_uid = AuthSubjectPolicy.auth_uid_for(agent_row[0], auth_uid or initiator)
        approval_mode = ApprovalModePolicy.resolve(
            version.spec, thread.approval_mode, payload.approval_mode
        )
        model = _model_for(version.spec, payload.model)

        # 同一会话串行，防止并发 run 撕裂 state（§9）。
        # run_id 预生成：它同时是锁的 owner 值，而锁必须先于 run 行拿到。
        run_id = uuid4()
        await self._serial.occupy(thread_id, owner=run_id)

        try:
            message = await self._threads.add_message(
                thread_id=thread_id, role="user", content=payload.content
            )
            if payload.approval_mode is not None:
                # 会话记住用户的选择，作用于之后的消息（输入框旁的模式选择器）
                thread.remember_mode(payload.approval_mode)
            if payload.model is not None:
                # 同上：输入框旁的模型选择器（开跑时由 executor/segment.py 换进主模型）
                thread.model = model
            run = await self._runs.create(
                run_id=run_id,
                thread_id=thread_id,
                agent_version_id=version.agent_version_uuid,
                created_by=initiator,
                auth_uid=auth_uid,
                auth_subject=agent_row[0].auth_subject,
                approval_mode=approval_mode,
            )
            await self._session.commit()
        except Exception:
            await self._serial.release(thread_id, owner=run_id)
            raise

        if idempotency_key:
            await self._relay.remember_idempotency(idempotency_key, run.run_uuid)

        await self._executor.dispatch(run.run_uuid)
        return RunAccepted(run_id=run.run_uuid, message_id=message.message_uuid, status="queued")

    # ------------------------------------------------------------------ 查询

    async def get(self, run_id: UUID) -> RunOut:
        run = await self._runs.get(run_id)
        if run is None:
            raise NotFound(f"run {run_id} 不存在", run_id=str(run_id))
        return _to_out(run)

    async def trace(self, run_id: UUID) -> RunTraceOut:
        """一轮已结束后的过程轨迹 —— 历史对话里的工具、委派、审批靠它重现。"""
        if await self._runs.get(run_id) is None:
            raise NotFound(f"run {run_id} 不存在", run_id=str(run_id))
        rows = await self._events.archived_run_trace(run_id)
        return RunTraceOut(
            data=[
                event_from_row(
                    run_id=row.run_uuid,
                    seq=row.seq,
                    thread_seq=row.thread_seq,
                    ts=row.ts,
                    type_=row.type,
                    depth=row.depth,
                    data=row.data,
                )
                for row in rows
            ]
        )

    async def cancel(self, run_id: UUID) -> RunOut:
        run = await self._runs.get(run_id)
        if run is None:
            raise NotFound(f"run {run_id} 不存在", run_id=str(run_id))
        if run.status in _TERMINAL_STATUSES:
            # ★ 父 run 已结束，子 run 却可能还在跑（例如父被重启回收、子还挂着）。
            #   页面上的「停止」针对的是父 run —— 直接 409 的话，用户永远停不掉那个子 run。
            if not await self._cancel_descendants(run_id):
                raise Conflict(f"run 已处于终止状态 {run.status!r}", status=run.status)
            return _to_out(run)
        await self._executor.cancel(run_id)

        # ★ 级联取消还在跑的子 run。
        #
        #   父 run 挂起时**没有进程**在盯着子 run —— 原先那个「父的轮询循环
        #   顺手取消子 run」的路径不存在了。不级联的话子 run 会一路跑到自己
        #   的超时，而 acp 的子 run 整段时间都占着一个 Pod；更难解释的是它
        #   跑完之后还会来唤醒一个已经被取消的父 run。
        #
        #   ★ 对 running 的父 run 同样发一遍：重复取消是幂等的（取消位就是
        #     一个 Redis 键），而少发一次的代价是一个跑飞的子 run。
        await self._cancel_descendants(run_id)

        return _to_out(run)

    async def _cancel_descendants(self, run_id: UUID) -> int:
        """逐层取消所有还没结束的子孙 run，返回取消了几个。

        ★ 要一直往下走：SubAgent 可以继续派 SubAgent。只取消直接子 run 的话，
          挂起中的子 run 被收尾了，它派出去的孙 run 却还在跑 —— 跑完还会去叫醒
          一个已经被取消的父 run。
        """
        cancelled = 0
        frontier = [run_id]
        while frontier:
            frontier = await self._continuation.unfinished_children_of(frontier)
            for child_id in frontier:  # 逐个：每个 run 各自锁行、各自收尾
                await self._executor.cancel(child_id)
            cancelled += len(frontier)
        return cancelled


__all__ = ["ApprovalModePolicy", "RunService"]


def _model_for(spec: dict, requested: str | None) -> str | None:
    """会话要记住的模型：选的就是智能体配置的主模型 → None（恢复跟随智能体，之后智能体改了
    模型会话也跟着变）。

    ★ 这里不查模型是否可用：开跑时 with_models 按智能体的 Key 检查（和智能体配置的模型
      同一道关），用不了这一轮不开始并说明原因，用户换一个即可。
    ★ CLI 智能体的模型在拉起 CLI 时就定了，对话里不能换（要换去智能体配置里改）。
    """
    if requested is None:
        return None
    from ..schemas.agent import AgentSpecIn

    parsed = AgentSpecIn.model_validate(spec)
    if parsed.kind != "native":
        raise InvalidModelChoice(
            "CLI 智能体不能在对话里换模型，请到智能体配置里修改", model=requested
        )
    return None if requested == parsed.model.model else requested


class ApprovalModePolicy:
    """这一轮的审批模式。"""

    @staticmethod
    def resolve(spec: dict, remembered: str | None, requested: str | None) -> str | None:
        """新 run 的审批模式：请求里选的 > 会话记住的 > 智能体默认。

        设计见 doc/native-approval-mode-design.html。

        ★ 请求里选的必须在智能体允许的范围里 —— 模式是权限，不能绕过作者的限制。会话记住的值可能
          已经不在范围里（作者后来收窄了），那就回落到默认，不报错。acp 智能体的权限由 CLI 的
          permission_mode 管，没有审批模式。
        """
        from ..schemas.agent import AgentSpecIn

        parsed = AgentSpecIn.model_validate(spec)
        if parsed.kind != "native":
            if requested is not None:
                raise InvalidApprovalMode("acp 智能体的权限由 CLI 的权限模式决定，不支持审批模式")
            return None
        approval = parsed.approval.to_engine()
        if requested is not None and requested not in approval.allowed_modes:
            raise InvalidApprovalMode(
                "所选的审批模式不在该智能体允许的范围里",
                approval_mode=requested,
                allowed=list(approval.allowed_modes),
            )
        return approval.resolve(requested or remembered)
