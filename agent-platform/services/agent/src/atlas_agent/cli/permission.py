from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import Awaitable, Callable, Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any, ClassVar, Protocol
from uuid import UUID, uuid4

from atlas_engine.contracts import tool_names
from atlas_engine.contracts.approval import approval_id_for
from atlas_engine.contracts.events import EventType
from atlas_engine.contracts.tool_names import (
    ASK_USER_QUESTION,
    NOTIFY_ME,
    PROPOSE_TASK,
    RENDER_CHART,
    REQUEST_TAKEOVER,
)
from atlas_engine.runtime import AskUserQuestionInput, QuestionResult, TakeoverAsk, TakeoverResult
from atlas_jsonrpc import current_request_id
from pydantic import ValidationError

from ..i18n import t

__all__ = ["ApprovalPort", "PermissionAsk", "PermissionDesk"]

logger = logging.getLogger(__name__)

Emit = Callable[[EventType, dict[str, Any]], None]

_READ_ONLY_PLATFORM_TOOLS = frozenset(
    f"mcp__atlas__{name}" for name in (RENDER_CHART, NOTIFY_ME, PROPOSE_TASK, ASK_USER_QUESTION)
)


class ApprovalPort(Protocol):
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
    ) -> str: ...

    async def outcome(self, approval_id: str) -> dict[str, Any]: ...

    async def wait(self, approval_id: str) -> str: ...

    async def expire(self, approval_id: str) -> None: ...


@dataclass
class _Pending:
    approval_id: str
    call_id: str | None
    withdrawn: asyncio.Event = field(default_factory=asyncio.Event)
    reason: str = ""
    waiting: bool = False


@dataclass(frozen=True)
class _Settled:
    ids: dict[str, str | None]
    outcome: dict[str, Any]
    withdrawn: bool


@dataclass(frozen=True)
class PermissionAsk:
    turn_id: str
    tool_call: dict[str, Any]
    options: tuple[dict[str, Any], ...] = ()

    @classmethod
    def of(cls, params: Mapping[str, Any]) -> PermissionAsk:
        request = params.get("request") or {}
        return cls(
            str(params.get("turnId") or ""),
            request.get("toolCall") or {},
            tuple(o for o in request.get("options") or [] if isinstance(o, dict)),
        )

    @property
    def call_id(self) -> str | None:
        return str(self.tool_call.get("toolCallId") or "") or None

    @property
    def tool_name(self) -> str:
        return str(self.tool_call.get("title") or self.tool_call.get("toolCallId") or "acp_tool")

    @property
    def args(self) -> dict[str, Any]:
        raw = self.tool_call.get("rawInput")
        if isinstance(raw, dict) and raw:
            return dict(raw)
        paths = [
            str(place["path"])
            for place in self.tool_call.get("locations") or []
            if isinstance(place, dict) and place.get("path")
        ]
        return {"paths": paths} if paths else {}


class OptionPolicy:
    REJECT: ClassVar[dict[str, Any]] = {"reject": True}

    @staticmethod
    def allow_once(ask: PermissionAsk) -> str | None:
        for option in ask.options:
            if option.get("kind") == "allow_once" and option.get("optionId"):
                return str(option["optionId"])
        return None

    @classmethod
    def pick(cls, state: str, ask: PermissionAsk) -> dict[str, Any]:
        if state != "approved":
            return dict(cls.REJECT)
        option = cls.allow_once(ask)
        if option is None:
            logger.warning("agent 没有提供 allow_once 选项，按拒绝处理")
            return dict(cls.REJECT)
        return {"optionId": option}


class DenialReporter:
    REASONS: ClassVar[dict[str, str]] = {
        "rejected": t("cli.userRejected"),
        "expired": t("cli.approvalExpired"),
        "failed": t("cli.approvalFailed"),
    }

    @classmethod
    def report(cls, ask: PermissionAsk, state: str) -> tuple[EventType, dict[str, Any]]:
        reason = cls.REASONS.get(state, state)
        return (
            EventType.TOOL_FAILED,
            {
                "call_id": ask.call_id or "",
                "name": ask.tool_name,
                "status": "error",
                "result": reason,
                "result_preview": reason,
                "error": reason,
            },
        )


class DecisionWaiter:
    def __init__(self, approvals: ApprovalPort) -> None:
        self._approvals = approvals

    async def wait(self, approval_id: str, withdrawn_event: asyncio.Event) -> str:
        withdrawn = asyncio.ensure_future(withdrawn_event.wait())
        decided: asyncio.Future[str] | None = None
        try:
            while True:
                decided = asyncio.ensure_future(self._approvals.wait(approval_id))
                await asyncio.wait({decided, withdrawn}, return_when=asyncio.FIRST_COMPLETED)
                if withdrawn.done():
                    with contextlib.suppress(Exception):
                        await self._approvals.expire(approval_id)
                    return "withdrawn"
                try:
                    return decided.result()
                except Exception:
                    logger.warning("等审批 %s 的决定时出错", approval_id, exc_info=True)
                    await asyncio.sleep(1.0)
        finally:
            for task in (withdrawn, decided):
                if task is not None and not task.done():
                    task.cancel()


class PermissionDesk:
    def __init__(
        self,
        approvals: ApprovalPort,
        emit: Emit,
        *,
        run_id: UUID | None = None,
        awaiting: Callable[[], Awaitable[None]] | None = None,
        announced: Iterable[str] = (),
    ) -> None:
        self._approvals = approvals
        self._waiter = DecisionWaiter(approvals)
        self._run_id = run_id
        self._emit = emit
        self._awaiting = awaiting
        self._pending: dict[Any, _Pending] = {}
        self._approval_ids: dict[Any, str] = {}
        self._announced = set(announced)
        self._tasks: set[asyncio.Task[Any]] = set()

    def waits(self) -> list[dict[str, str]]:
        pending = list(self._pending.values())
        if not all(p.waiting and p.call_id for p in pending):
            return []
        return [
            {"tool_call_id": p.call_id or "", "reason": "approval", "token": p.approval_id}
            for p in pending
        ]

    async def ask(self, ask: PermissionAsk) -> dict[str, Any]:
        ask_id = current_request_id()
        name, call_id, args = ask.tool_name, ask.call_id, ask.args
        if name in _READ_ONLY_PLATFORM_TOOLS and OptionPolicy.allow_once(ask):
            return OptionPolicy.pick("approved", ask)
        approval_id = self._approval_ids.setdefault(ask_id, self._approval_id(call_id))
        pending = _Pending(approval_id, call_id)
        self._pending[ask_id] = pending
        try:
            state = await self._approvals.check(
                approval_id=approval_id, tool_name=name, args=args, tool_call_id=call_id
            )
            await self._sync_awaiting()
            if state == "pending":
                self._announce(
                    {
                        "approval_id": approval_id,
                        "tool_name": name,
                        "args": args,
                        "reason": t("cli.asksPermission"),
                    }
                )
                pending.waiting = True
                state = await self._waiter.wait(approval_id, pending.withdrawn)
                pending.waiting = False
                await self._sync_awaiting()
        finally:
            self._pending.pop(ask_id, None)

        if state == "withdrawn":
            if pending.reason == "expired":
                self._emit(*DenialReporter.report(ask, "expired"))
            return OptionPolicy.pick(state, ask)
        if state != "approved":
            self._emit(*DenialReporter.report(ask, state))
        return OptionPolicy.pick(state, ask)

    async def call_tool(self, params: dict[str, Any]) -> dict[str, Any]:
        name = str(params.get("name") or "")
        try:
            match name:
                case tool_names.REQUEST_TAKEOVER:
                    return await self._request_takeover(params)
                case tool_names.ASK_USER_QUESTION:
                    return await self._ask_user(params)
        except ValidationError as exc:
            reason = "；".join(str(e.get("msg")) for e in exc.errors()[:3])
            return {"content": f"参数不合法，请按说明修正后重新调用：{reason}", "isError": True}
        return {"content": f"平台没有工具 {name}", "isError": True}

    async def _request_takeover(self, params: dict[str, Any]) -> dict[str, Any]:
        ask = TakeoverAsk.parse(params.get("arguments"))
        settled = await self._put_to_user(
            params,
            tool=REQUEST_TAKEOVER,
            args=ask.model_dump(),
            kind="takeover",
            source="browser",
            reason=ask.reason,
        )
        if settled.withdrawn:
            return {"content": "接管已失效", "isError": True}
        text, error = TakeoverResult.of(settled.outcome)
        told: dict[str, Any] = {**settled.ids, "decision": settled.outcome.get("status")}
        if note := str(settled.outcome.get("feedback") or "").strip():
            told["note"] = note
        if isinstance(login := settled.outcome.get("login"), dict):
            told["login"] = login
        self._emit(EventType.TAKEOVER_SETTLED, told)
        return {"content": text, "isError": error}

    async def _ask_user(self, params: dict[str, Any]) -> dict[str, Any]:
        ask = AskUserQuestionInput.model_validate(params.get("arguments") or {})
        settled = await self._put_to_user(
            params,
            tool=ASK_USER_QUESTION,
            args=ask.model_dump(),
            kind="question",
            source="ask_user",
            reason=None,
        )
        outcome = "expired" if settled.withdrawn else settled.outcome
        result = QuestionResult.of(ask.questions, outcome)
        if result.answered is not None:
            self._emit(EventType.QUESTION_ANSWERED, {**settled.ids, **result.answered})
        return {"content": result.text, "isError": result.failed}

    async def _put_to_user(
        self,
        params: dict[str, Any],
        *,
        tool: str,
        args: dict[str, Any],
        kind: str,
        source: str,
        reason: str | None,
    ) -> _Settled:
        ask_id = current_request_id()
        call_id = str(params.get("callId") or "") or None
        approval_id = self._approval_ids.setdefault(ask_id, self._approval_id(call_id))
        pending = _Pending(approval_id, call_id)
        self._pending[ask_id] = pending
        ids = {"approval_id": approval_id, "tool_call_id": call_id}
        try:
            state = await self._approvals.check(
                approval_id=approval_id,
                tool_name=tool,
                args=args,
                tool_call_id=call_id,
                kind=kind,
                source=source,
                reason=reason,
            )
            await self._sync_awaiting()
            if state == "pending":
                self._announce(
                    {
                        **ids,
                        "tool_name": tool,
                        "args": args,
                        "reason": reason,
                        "approval_kind": kind,
                        "source": source,
                        "accepts_feedback": True,
                    }
                )
                pending.waiting = True
                state = await self._waiter.wait(approval_id, pending.withdrawn)
                pending.waiting = False
                await self._sync_awaiting()
        finally:
            self._pending.pop(ask_id, None)
        outcome: dict[str, Any] = {"status": state}
        if state in ("approved", "rejected"):
            try:
                outcome = await self._approvals.outcome(approval_id)
            except Exception:
                logger.warning("取 %s 的结果失败", approval_id, exc_info=True)
        return _Settled(ids, outcome, withdrawn=state == "withdrawn")

    def _announce(self, required: dict[str, Any]) -> None:
        if required["approval_id"] in self._announced:
            return
        self._announced.add(required["approval_id"])
        self._emit(EventType.APPROVAL_REQUIRED, required)

    def _approval_id(self, call_id: str | None) -> str:
        if self._run_id is not None and call_id:
            return approval_id_for(str(self._run_id), call_id)
        return str(uuid4())

    def withdraw(self, ask_id: Any, reason: str) -> None:
        pending = self._pending.get(ask_id)
        if pending is None:
            approval_id = self._approval_ids.get(ask_id)
            if approval_id is not None:
                task = asyncio.create_task(self._expire(approval_id))
                self._tasks.add(task)
                task.add_done_callback(self._tasks.discard)
            return
        pending.reason = reason
        pending.withdrawn.set()

    async def _expire(self, approval_id: str) -> None:
        with contextlib.suppress(Exception):
            await self._approvals.expire(approval_id)
        await self._sync_awaiting()

    async def _sync_awaiting(self) -> None:
        if self._awaiting is None:
            return
        try:
            await self._awaiting()
        except Exception:
            logger.warning("run %s 的 awaiting_user 没写上", self._run_id, exc_info=True)
