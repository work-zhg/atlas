from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from dataclasses import replace
from typing import Any

from atlas_base import SOURCE_LOCALE
from atlas_engine.contracts import EntryKind
from atlas_engine.contracts.calls import CallRecord
from atlas_engine.contracts.ledger import Opening
from atlas_engine.contracts.spec import AgentSpec, spec_for_subagent
from sqlalchemy.ext.asyncio import AsyncSession

from ..approval import ApprovalService
from ..db.models import AgentVersion, Run, Thread
from ..repositories.agent import AgentRepository
from ..repositories.call import CallRepository
from ..repositories.carried_state import CarriedStateRepository
from ..repositories.cli_session import CliSessionRepository
from ..repositories.ledger import LedgerRepository, entry_of
from ..repositories.thread_context import ThreadContextRepository
from ..services.agent_spec import spec_of
from ..services.subagent import SubAgentResult
from .segment_data import Segment

__all__ = ["SegmentLoader", "tokens_by_reason", "waits_of"]

logger = logging.getLogger(__name__)


class SegmentLoader:
    async def spec(
        self, session: AsyncSession, run: Run, thread: Thread, version: AgentVersion
    ) -> AgentSpec:
        found = await AgentRepository(session).get(thread.agent_uuid)
        spec = spec_of(version, found[0] if found is not None else None)
        if thread.subagent_name:
            return spec_for_subagent(spec, thread.subagent_name)
        if run.model and spec.kind == "native":
            return replace(spec, model=replace(spec.model, model=run.model))
        return spec

    async def load(
        self,
        session: AsyncSession,
        run: Run,
        thread: Thread,
        version: AgentVersion,
        spec: AgentSpec,
    ) -> Segment:
        native = spec.kind == "native"
        context = await ThreadContextRepository(session).get(thread.thread_uuid)
        rows = await LedgerRepository(session).rows(
            thread.thread_uuid,
            after=context.compacted_to if context is not None else 0,
            run_id=run.run_uuid,
        )
        calls = await CallRepository(session).of_run(run.run_uuid)
        waits = waits_of(run, calls)
        if native:
            open_calls = {record.call.id for record in calls}
            waits = {call_id: wait for call_id, wait in waits.items() if call_id in open_calls}
        asked = next(
            (
                index
                for index, row in enumerate(rows)
                if row.run_uuid == run.run_uuid and row.kind == EntryKind.USER
            ),
            None,
        )
        resume = any(row.run_uuid == run.run_uuid and row.kind == EntryKind.REPLY for row in rows)
        before = rows if resume or asked is None else rows[:asked]
        question = rows[asked] if asked is not None else None
        return Segment(
            spec=spec,
            thread=thread,
            agent_version_id=version.agent_version_uuid,
            entries=[entry_of(row) for row in rows],
            calls=calls,
            opening=Opening.from_json(context.opening) if context and context.opening else None,
            question=question.content if question is not None else [],
            input_content=entry_of(question).content if question is not None else [],
            input_at=question.created_at if question is not None else None,
            history_upto=before[-1].created_at if before else None,
            resume=resume,
            start_seq=run.last_seq,
            base_depth=run.depth,
            waiting_on=waits,
            decisions=await self._decided(session, waits),
            run_state=await CarriedStateRepository(session).load(run.run_uuid),
            approval_mode=(
                spec.approval.resolve(run.approval_mode or thread.approval_mode)
                if native
                else run.approval_mode
            ),
            compact_count=context.compact_count if context is not None else 0,
            loaded=context.loaded if context is not None else None,
            locale=run.locale or SOURCE_LOCALE,
            timezone=run.timezone,
            **({} if native else await self._cli(session, thread)),
        )

    async def _cli(self, session: AsyncSession, thread: Thread) -> dict[str, Any]:
        row = await CliSessionRepository(session).get(thread.thread_uuid)
        if row is None:
            return {}
        return {
            "cli_session_id": row.agent_session_id,
            "cli_bridge_instance": row.bridge_instance,
            "cli_acked_seq": row.acked_seq,
        }

    async def _decided(self, session: AsyncSession, waits: Mapping[str, Any]) -> dict[str, Any]:
        tokens = tokens_by_reason(waits)
        outcomes = await ApprovalService(session).results(tokens.get("approval", []))
        decided: dict[str, Any] = {
            token: outcome for token, outcome in outcomes.items() if outcome["status"] != "pending"
        }
        return decided | await SubAgentResult.of(session, tokens.get("subagent", []))


def waits_of(run: Run, calls: Sequence[CallRecord]) -> dict[str, Any]:
    waits = run.waiting_on if isinstance(run.waiting_on, dict) else {}
    settled = {record.call.id for record in calls if record.settled}
    return {
        call_id: wait
        for call_id, wait in waits.items()
        if call_id not in settled and isinstance(wait, dict)
    }


def tokens_by_reason(waits: Mapping[str, Any]) -> dict[str, list[str]]:
    tokens: dict[str, list[str]] = {}
    for wait in waits.values():
        tokens.setdefault(str(wait.get("reason") or ""), []).append(str(wait.get("token") or ""))
    return tokens
