from __future__ import annotations

import asyncio
import logging
from typing import Any
from uuid import UUID, uuid4

from atlas_base import current_locale
from atlas_engine.runtime import extract_text
from atlas_redis import RedisClient
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth.subject import AuthSubjectPolicy
from ..db.models import Run
from ..domain.references import ReferenceBlocks
from ..domain.run_executor import RunExecutor
from ..errors import Conflict, InvalidApprovalMode, InvalidModelChoice, NotFound, ThreadLocked
from ..i18n import t
from ..repositories.agent import AgentRepository
from ..repositories.continuation import ContinuationQueries
from ..repositories.event_archive import EventArchive
from ..repositories.ledger import LedgerRepository
from ..repositories.run import RunRepository
from ..repositories.thread import ThreadRepository
from ..schemas.run import RunAccepted, RunCreate, RunOut, RunTraceOut
from ..settings import Settings
from ..stream.relay import EventRelay, event_from_row
from .interjection import Interjections
from .thread_serial import ThreadSerial
from .title import fallback_title

logger = logging.getLogger(__name__)

_TERMINAL_STATUSES = {"succeeded", "failed", "cancelled", "interrupted"}
_JUST_ENDED_TRIES = 5
_JUST_ENDED_WAIT_S = 0.3


def _to_out(run: Run) -> RunOut:
    return RunOut(
        id=run.run_uuid,
        thread_id=run.thread_uuid,
        parent_run_id=run.parent_run_uuid,
        status=run.status,  # type: ignore[arg-type]
        awaiting_user=run.awaiting_user,
        error_kind=run.error_kind,
        error_message=run.problem,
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
        self._session = session
        self._executor = executor
        self._runs = RunRepository(session)
        self._events = EventArchive(session)
        self._continuation = ContinuationQueries(session)
        self._threads = ThreadRepository(session)
        self._agents = AgentRepository(session)
        self._relay = EventRelay(redis, ttl_s=settings.run_events_ttl_s)
        self._serial = ThreadSerial(self._runs, self._relay, lease_s=settings.run_lease_s)

    async def create(
        self,
        thread_id: UUID,
        payload: RunCreate,
        *,
        idempotency_key: str | None,
        initiator: UUID | None = None,
        auth_uid: UUID | None = None,
        agent_version_id: UUID | None = None,
        timezone: str | None = None,
        run_id: UUID | None = None,
    ) -> RunAccepted:
        if idempotency_key:
            existing = await self._relay.lookup_idempotency(idempotency_key)
            if existing is not None:
                run = await self._runs.get(existing)
                if run is not None:
                    return RunAccepted(
                        run_id=run.run_uuid,
                        message_id=UUID(int=0),
                        status=run.status,  # type: ignore[arg-type]
                    )

        found = await self._threads.get(thread_id)
        if found is None:
            raise NotFound(t("chat.missingId", thread_id=thread_id), thread_id=str(thread_id))
        thread, agent = found

        agent_row = await self._agents.get(agent.agent_uuid)
        if agent_row is None or agent_row[0].current_version_uuid is None:
            raise NotFound(
                t("agent.noUsableVersion", agent_uuid=agent.agent_uuid),
                agent_id=str(agent.agent_uuid),
            )
        version = agent_row[1]
        if agent_version_id is not None and agent_version_id != version.agent_version_uuid:
            override = await self._agents.version(agent_version_id)
            if override is None or override.agent_uuid != agent.agent_uuid:
                raise NotFound(t("run.noVersion"), agent_version_id=str(agent_version_id))
            version = override
        auth_uid = AuthSubjectPolicy.auth_uid_for(agent_row[0], auth_uid or initiator)
        approval_mode = ApprovalModePolicy.resolve(
            version.spec, thread.approval_mode, payload.approval_mode
        )
        model = ModelPolicy.resolve(version.spec, payload.model)
        content = [*payload.content, *ReferenceBlocks.of(payload.references)]
        if payload.approval_mode is not None:
            thread.remember_mode(payload.approval_mode)
        if payload.model is not None:
            thread.model = model

        run_id = run_id or uuid4()
        if payload.interject and version.spec.get("kind") != "cli":
            waiting = await self._occupy_or_wait(
                thread_id, content, run_id=run_id, by=initiator, key=idempotency_key
            )
            if waiting is not None:
                return waiting
        else:
            await self._serial.occupy(thread_id, owner=run_id)

        try:
            if (question := extract_text(payload.content)).strip():
                await self._threads.set_placeholder_title(thread_id, title=fallback_title(question))
            run = await self._runs.create(
                run_id=run_id,
                thread_id=thread_id,
                agent_version_id=version.agent_version_uuid,
                created_by=initiator,
                auth_uid=auth_uid,
                auth_subject=agent_row[0].auth_subject,
                approval_mode=approval_mode,
                model=thread.model,
                locale=current_locale(),
                timezone=timezone,
            )
            message = await LedgerRepository(self._session).say(thread_id, content, run_id=run_id)
            message_id = message.message_uuid
            await self._session.commit()
        except Exception:
            await self._serial.release(thread_id, owner=run_id)
            raise

        if idempotency_key:
            await self._relay.remember_idempotency(idempotency_key, run.run_uuid)

        await self._executor.dispatch(run.run_uuid)
        return RunAccepted(run_id=run.run_uuid, message_id=message_id, status="queued")

    async def _occupy_or_wait(
        self,
        thread_id: UUID,
        content: list[dict[str, Any]],
        *,
        run_id: UUID,
        by: UUID | None,
        key: str | None,
    ) -> RunAccepted | None:
        inputs = Interjections(self._session)
        left = _JUST_ENDED_TRIES
        # 逐次：上一次运行刚结束、会话还没放手时，稍等一下再开新的一次
        while (waiting := await inputs.add(thread_id, content, by=by, key=key)) is None:
            try:
                await self._serial.occupy(thread_id, owner=run_id)
                return None
            except ThreadLocked:
                left -= 1
                if not left:
                    raise
            await asyncio.sleep(_JUST_ENDED_WAIT_S)
        return waiting

    async def get(self, run_id: UUID) -> RunOut:
        run = await self._runs.get(run_id)
        if run is None:
            raise NotFound(t("run.missingId", run_id=run_id), run_id=str(run_id))
        return _to_out(run)

    async def trace(self, run_id: UUID) -> RunTraceOut:
        if await self._runs.get(run_id) is None:
            raise NotFound(t("run.missingId", run_id=run_id), run_id=str(run_id))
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
            raise NotFound(t("run.missingId", run_id=run_id), run_id=str(run_id))
        if run.status in _TERMINAL_STATUSES:
            if not await self._cancel_descendants(run_id):
                raise Conflict(t("run.alreadyEnded", status=repr(run.status)), status=run.status)
            return _to_out(run)
        await self._relay.request_cancel(run_id)
        await self._cancel_descendants(run_id)
        await self._executor.cancel(run_id)
        return _to_out(run)

    async def _cancel_descendants(self, run_id: UUID) -> int:
        cancelled = 0
        frontier = [run_id]
        while frontier:
            frontier = await self._continuation.unfinished_children_of(frontier)
            for child_id in frontier:  # 逐个：每个 run 各自锁行、各自收尾
                await self._executor.cancel(child_id)
            cancelled += len(frontier)
        return cancelled


__all__ = ["ApprovalModePolicy", "ModelPolicy", "RunService"]


class ModelPolicy:
    @staticmethod
    def resolve(spec: dict, requested: str | None) -> str | None:
        if requested is None:
            return None
        from ..schemas.agent import AgentSpecIn

        parsed = AgentSpecIn.model_validate(spec)
        if parsed.kind != "native":
            raise InvalidModelChoice(t("run.cliModel"), model=requested)
        return None if requested == parsed.model.model else requested


class ApprovalModePolicy:
    @staticmethod
    def resolve(spec: dict, remembered: str | None, requested: str | None) -> str | None:
        from ..schemas.agent import AgentSpecIn

        parsed = AgentSpecIn.model_validate(spec)
        if parsed.kind != "native":
            if requested is not None:
                raise InvalidApprovalMode(t("run.cliNoApproval"))
            return None
        approval = parsed.approval.to_engine()
        if requested is not None and requested not in approval.allowed_modes:
            raise InvalidApprovalMode(
                t("run.modeNotAllowed"),
                approval_mode=requested,
                allowed=list(approval.allowed_modes),
            )
        return approval.resolve(requested or remembered)
