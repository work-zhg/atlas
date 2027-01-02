from __future__ import annotations

import logging
from collections.abc import Iterable, Sequence
from typing import Any, Protocol
from uuid import UUID

from atlas_base import said
from atlas_engine.contracts import ApprovalState, Decision
from atlas_engine.runtime import resolve_answers
from atlas_notices import Notices
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ..db.models import Approval
from ..errors import Conflict, InvalidAnswers, InvalidApprovalMode, NotFound
from ..i18n import t
from ..notices import APPROVAL_DECIDED
from ..repositories.approval import ApprovalRepository
from ..telemetry import semconv as _sc
from ..telemetry import tracer as _tracer

logger = logging.getLogger(__name__)


class DecisionListener(Protocol):
    async def decided(self, run_id: UUID, approval_id: UUID) -> None: ...


class ApprovalService:
    def __init__(
        self,
        session: AsyncSession,
        *,
        listener: DecisionListener | None = None,
        notices: Notices | None = None,
    ) -> None:
        self._session = session
        self._repo = ApprovalRepository(session)
        self._listener = listener
        self._notices = notices

    async def get(self, approval_id: UUID) -> Approval | None:
        return await self._repo.get(approval_id)

    async def pending(self, run_id: UUID) -> list[Approval]:
        return await self._repo.list_pending(run_id)

    async def settled(self, run_id: UUID) -> list[Approval]:
        return await self._repo.list_settled(run_id)

    async def decide(
        self,
        approval_id: UUID,
        decision: Decision,
        *,
        by: UUID,
        mode: str | None = None,
        feedback: str | None = None,
        answers: list[dict[str, Any]] | None = None,
    ) -> Approval:
        approval = await self._pending(approval_id)
        if approval.kind == "takeover":
            raise Conflict(t("approval.takeoverOnCard"), approval_id=str(approval_id))
        outcome = DecisionRules.outcome(
            approval,
            decision=decision,
            approval_mode=mode,
            feedback=feedback,
            answers=answers,
        )
        return await self._decide(approval, decision, by=by, outcome=outcome)

    async def decide_takeover(
        self,
        approval_id: UUID,
        decision: Decision,
        *,
        by: UUID,
        note: str | None = None,
        login: dict[str, Any] | None = None,
    ) -> Approval:
        approval = await self._pending(approval_id)
        if approval.kind != "takeover":
            raise Conflict(t("approval.notTakeover"), approval_id=str(approval_id))
        outcome: dict[str, Any] = {}
        if note and note.strip():
            outcome["feedback"] = note.strip()
        if login is not None:
            outcome["login"] = login
        return await self._decide(approval, decision, by=by, outcome=outcome)

    async def _pending(self, approval_id: UUID) -> Approval:
        approval = await self._repo.get(approval_id)
        if approval is None:
            raise NotFound(t("approval.missing"), approval_id=str(approval_id))
        if approval.status != "pending":
            raise Conflict(t("approval.settled"), approval_id=str(approval_id))
        return approval

    async def _decide(
        self, approval: Approval, decision: Decision, *, by: UUID, outcome: dict[str, Any]
    ) -> Approval:
        approval_id = approval.approval_uuid
        if not await self._repo.decide(approval_id, decision=decision, user_id=by, outcome=outcome):
            raise Conflict(t("approval.settled"), approval_id=str(approval_id))
        if self._notices is not None:
            self._notices.after_commit(self._session, APPROVAL_DECIDED, approval_id)
        await self._session.commit()
        if self._listener is not None:
            await self._listener.decided(approval.run_uuid, approval_id)
        return approval

    async def results(self, tokens: Iterable[str]) -> dict[str, dict[str, Any]]:
        ids: dict[str, UUID] = {}
        out: dict[str, dict[str, Any]] = {}
        for token in tokens:
            out[token] = {"status": "failed"}
            try:
                ids[token] = UUID(token)
            except ValueError:
                logger.warning("waiting_on 里的 approval token 非法：%r", token)
        rows = await self._repo.get_many(ids.values())
        for token, approval_id in ids.items():
            if (row := rows.get(approval_id)) is None:
                continue
            extra = row.outcome if isinstance(row.outcome, dict) else {}
            picked = {k: extra[k] for k in ("mode", "feedback", "answers", "login") if extra.get(k)}
            out[token] = {"status": row.status, **picked}
        return out

    async def expire_run(self, run_id: UUID) -> int:
        return await self._repo.expire_pending(run_id)


class RunApprovalGate:
    def __init__(self, sessionmaker: async_sessionmaker[AsyncSession], run_id: UUID) -> None:
        self._sessionmaker = sessionmaker
        self._run_id = run_id

    async def check(
        self,
        *,
        approval_id: str,
        tool_name: str,
        args: dict[str, Any],
        kind: str = "tool",
        source: str | None = None,
        reason: str | None = None,
        tool_call_id: str | None = None,
        execution_modes: Sequence[str] | None = None,
    ) -> ApprovalState:
        aid = UUID(approval_id)
        try:
            async with self._sessionmaker() as session:
                approvals = ApprovalRepository(session)
                existing = await approvals.get(aid)
                if existing is not None:
                    return existing.status  # type: ignore[return-value]

                await approvals.create(
                    approval_id=aid,
                    run_id=self._run_id,
                    tool_name=tool_name,
                    args=args,
                    tool_call_id=tool_call_id or _tool_call_id_of(args),
                    kind=kind,
                    source=source,
                    reason=reason,
                    execution_modes=list(execution_modes) if execution_modes is not None else None,
                )
                await session.commit()
        except Exception:
            logger.exception("审批落库失败，按不放行处理 approval=%s", approval_id)
            return "failed"

        _tracer().start_span(
            "approval_requested",
            attributes={
                _sc.TOOL_NAME: tool_name,
                _sc.RUN_ID: str(self._run_id),
                "atlas.approval.id": approval_id,
            },
        ).end()
        return "pending"

    async def withdraw(self, approval_ids: Sequence[str]) -> None:
        if not approval_ids:
            return
        async with self._sessionmaker() as session:
            await ApprovalRepository(session).expire_many(
                self._run_id, [UUID(approval_id) for approval_id in approval_ids]
            )
            await session.commit()


class OnlineApprovals:
    def __init__(
        self,
        sessionmaker: async_sessionmaker[AsyncSession],
        notices: Notices,
        run_id: UUID,
    ) -> None:
        self._sessionmaker = sessionmaker
        self._notices = notices
        self._gate = RunApprovalGate(sessionmaker, run_id)

    async def check(
        self,
        *,
        approval_id: str,
        tool_name: str,
        args: dict[str, Any],
        tool_call_id: str | None = None,
        kind: str = "tool",
        source: str | None = None,
        reason: str | None = None,
    ) -> ApprovalState:
        return await self._gate.check(
            approval_id=approval_id,
            tool_name=tool_name,
            args=args,
            tool_call_id=tool_call_id,
            kind=kind,
            source=source,
            reason=reason,
        )

    async def outcome(self, approval_id: str) -> dict[str, Any]:
        async with self._sessionmaker() as session:
            return (await ApprovalService(session).results([approval_id]))[approval_id]

    async def wait(self, approval_id: str) -> str:
        async def settled() -> str | None:
            state = await self._status(approval_id)
            return None if state == "pending" else state

        state = await self._notices.wait_for(APPROVAL_DECIDED, approval_id, settled)
        assert state is not None
        return state

    async def expire(self, approval_id: str) -> None:
        async with self._sessionmaker() as session:
            await ApprovalRepository(session).expire(UUID(approval_id))
            await session.commit()

    async def _status(self, approval_id: str) -> str:
        return str((await self.outcome(approval_id))["status"])


def _tool_call_id_of(args: dict[str, Any]) -> str | None:
    found = args.get("toolCallId") or args.get("tool_call_id")
    return str(found) if found else None


class DecisionRules:
    @staticmethod
    def outcome(
        approval: Approval,
        *,
        decision: Decision,
        approval_mode: str | None,
        feedback: str | None,
        answers: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        outcome: dict[str, Any] = {}
        if feedback and feedback.strip():
            outcome["feedback"] = feedback.strip()
        if approval.kind == "question" and decision == "approved":
            questions = (approval.args or {}).get("questions") or []
            try:
                outcome["answers"] = resolve_answers(questions, answers)
            except ValueError as exc:
                raise InvalidAnswers(said(exc)) from exc
        if approval.kind == "plan" and decision == "approved":
            allowed = list(approval.execution_modes or [])
            if approval_mode not in allowed:
                raise InvalidApprovalMode(
                    t("approval.modeRequired"),
                    approval_mode=approval_mode,
                    allowed=allowed,
                )
            outcome["mode"] = approval_mode
        return outcome
