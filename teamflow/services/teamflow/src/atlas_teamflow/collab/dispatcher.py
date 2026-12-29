from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from typing import Any
from uuid import UUID

from atlas_base import speaking, utcnow
from atlas_notices import CatchUpReason, Notices, Signal
from atlas_tenancy import TenantScope, TenantSweep
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ..agentplatform import RunBusy
from ..errors import TFError
from ..i18n import t
from ..notices import NODE_PENDING
from ..outbound import acting_as
from ..process.service import NodeContext, ProcessService
from .atlas import AtlasSessions
from .models import Instruction
from .repository import SessionRepository

__all__ = ["InstructionDispatcher"]

log = logging.getLogger("atlas_teamflow.collab")

_PARALLEL = 8


class InstructionDispatcher:
    def __init__(
        self,
        sessions: Callable[[], async_sessionmaker[AsyncSession]],
        atlas: AtlasSessions,
        process_of: Callable[[AsyncSession], ProcessService],
    ) -> None:
        self._sessions = sessions
        self.atlas = atlas
        self._process_of = process_of
        self._tasks: set[asyncio.Task[Any]] = set()
        self._slots = asyncio.Semaphore(_PARALLEL)

    def follow(self, notices: Notices) -> None:
        async def pending(signal: Signal) -> None:
            tenant = TenantScope.require()
            for node_uuid in signal.uuids:
                task = asyncio.create_task(self._deliver_quietly(tenant, node_uuid))
                self._tasks.add(task)
                task.add_done_callback(self._tasks.discard)

        async def missed(_: CatchUpReason) -> None:
            await self.sweep()

        notices.on(NODE_PENDING, pending, catch_up=missed)

    async def drain(self) -> None:
        while self._tasks:
            batch = list(self._tasks)
            await asyncio.gather(*batch, return_exceptions=True)
            self._tasks.difference_update(batch)

    async def _deliver_quietly(self, tenant: UUID, node_uuid: UUID) -> None:
        try:
            async with self._slots:
                with TenantScope.enter(tenant):
                    await self.deliver(node_uuid)
        except Exception:
            log.exception("投递节点 %s 失败，等扫描重试", node_uuid)

    async def sweep(self) -> tuple[int, int]:
        async def fetch() -> list[tuple[UUID, UUID]]:
            async with self._sessions()() as s:
                return await SessionRepository(s).pending_sessions()

        return await TenantSweep.each(fetch, self.deliver)

    async def deliver(self, node_uuid: UUID) -> bool:
        async with self._sessions()() as s:
            repo = SessionRepository(s)
            process = self._process_of(s)
            ctx = await process.node_context(node_uuid)
            await s.commit()
            ns = await repo.lock(node_uuid, skip_locked=True)
            if ns is None:
                return False
            did = False
            if ns.cancel_pending:
                if ns.last_run_id:
                    try:
                        with acting_as(ctx.started_by):
                            await self.atlas.cancel(ns.last_run_id)
                    except TFError as exc:
                        log.warning(
                            "取消节点 %s 的 run %s 失败，等扫描重试：%s",
                            node_uuid,
                            ns.last_run_id,
                            exc.message,
                        )
                        await s.commit()
                        return False
                ns.cancel_pending = False
                did = True
                await s.commit()
                ns = await repo.lock(node_uuid)
                assert ns is not None
            if ns.state != "active":
                await s.commit()
                return did
            ins = await repo.next_queued(ns.uuid)
            if ins is None:
                await s.commit()
                return did
            if ctx.process_status != "running":
                ins.status = "cancelled"
                await s.commit()
                return did
            agent = ns.atlas_agent_id or ctx.atlas_agent_id
            if agent is None:
                ins.problem = t("work.noAgent")
                await s.commit()
                return did
            try:
                if ns.atlas_thread_id is None:
                    with acting_as(ctx.started_by), speaking(ctx.locale):
                        ns.atlas_thread_id = await self.atlas.create_thread(
                            agent,
                            title=f"F-{ctx.process_no} {ctx.process_title} · {ctx.node_name}",
                            app_workspace=ctx.space_uuid,
                        )
                    ns.atlas_agent_id = agent
                    await s.commit()
                    ns = await repo.lock(node_uuid)
                    assert ns is not None and ns.atlas_thread_id is not None
                with acting_as(ins.author or ctx.started_by), speaking(ctx.locale):
                    run_id = await self.atlas.send(
                        ns.atlas_thread_id,
                        [{"type": "text", "text": ins.text}],
                        idem=str(ins.uuid),
                    )
            except RunBusy:
                ins.problem = t("work.stillRunning")
                await s.commit()
                return did
            except TFError as exc:
                ins.problem = exc.message
                log.warning("投递节点 %s 的指令失败，等扫描重试：%s", node_uuid, exc.message)
                await s.commit()
                return did
            ns.last_run_id = run_id
            await s.commit()
            await self._mark_sent(s, process, ctx, ins, run_id)
            return True

    @staticmethod
    async def _mark_sent(
        s: AsyncSession, process: ProcessService, ctx: NodeContext, ins: Instruction, run_id: str
    ) -> None:
        proc = await process.get(ctx.process_uuid, lock=True)
        await s.refresh(ins)
        if ins.status != "sent":
            ins.status, ins.atlas_run_id, ins.sent_at, ins.problem = (
                "sent",
                run_id,
                utcnow(),
                None,
            )
            process.emit(
                proc,
                "instruction.sent",
                ctx.node_id,
                kind=ins.kind,
                round=ins.round,
                run=run_id,
            )
        await s.commit()
