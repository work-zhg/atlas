from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from pydantic import ValidationError

from atlas_engine.contracts import ApprovalGate
from atlas_engine.contracts.approval import approval_id_for
from atlas_engine.contracts.calls import CallResult, Outcome, ToolCall
from atlas_engine.contracts.events import EventType
from atlas_engine.contracts.permission import ToolEffect
from atlas_engine.contracts.tool_names import ASK_USER_QUESTION, REQUEST_TAKEOVER
from atlas_engine.contracts.tools import OnBreak, ToolSpec
from atlas_engine.kernel.emit import emit
from atlas_engine.kernel.gates.base import PASS, Gate, Held, Refused, Ruling, ask_event, refuse
from atlas_engine.kernel.tools.questions import (
    ASK_USER_DESCRIPTION,
    NO_GATE_RESULT,
    AskUserQuestionInput,
    QuestionResult,
)
from atlas_engine.kernel.tools.takeover import (
    NO_GATE,
    TAKEOVER_DESCRIPTION,
    TakeoverAsk,
    TakeoverResult,
)
from atlas_engine.kernel.turn import Turn

__all__ = ["AskGate", "TakeoverGate", "handled_by_gate", "question_tool", "takeover_tool"]


async def handled_by_gate(**_args: Any) -> str:
    raise RuntimeError("这个工具的结果由关卡给出，不会被直接执行")


def question_tool() -> ToolSpec:
    return _person_tool(ASK_USER_QUESTION, ASK_USER_DESCRIPTION, AskUserQuestionInput)


def takeover_tool() -> ToolSpec:
    return _person_tool(REQUEST_TAKEOVER, TAKEOVER_DESCRIPTION, TakeoverAsk)


def _person_tool(name: str, description: str, parameters: Any) -> ToolSpec:
    return ToolSpec(
        name=name,
        description=description,
        parameters=parameters,
        call=handled_by_gate,
        effect=ToolEffect.PLAN,
        on_break=OnBreak.RERUN,
        timeout_s=None,
    )


class _PersonGate(Gate):
    tool = ""

    def __init__(self, gate: ApprovalGate | None) -> None:
        self._gate = gate

    async def admit(self, turn: Turn, call: ToolCall) -> Ruling:
        if call.name != self.tool:
            return PASS
        approval_id = approval_id_for(turn.run_id, call.id)
        if (wait := turn.waits.get(call.id)) is not None:
            outcome = turn.decisions.get(str(wait.get("token") or ""))
            return Held(wait) if outcome is None else self._told(call, approval_id, outcome)
        if self._gate is None:
            return refuse(call, self._nobody())
        ask = self._ask(call)
        status = await self._gate.check(
            approval_id=approval_id, tool_name=call.name, tool_call_id=call.id, **ask
        )
        if status != "pending":
            return self._told(call, approval_id, {"status": status})
        shown = ask_event(call, approval_id=approval_id, **ask)
        return Held({"reason": "approval", "token": approval_id}, ask=shown)

    def _nobody(self) -> str:
        raise NotImplementedError

    def _ask(self, call: ToolCall) -> dict[str, Any]:
        raise NotImplementedError

    def _told(self, call: ToolCall, approval_id: str, outcome: Mapping[str, Any] | str) -> Refused:
        raise NotImplementedError


class AskGate(_PersonGate):
    tool = ASK_USER_QUESTION

    def _nobody(self) -> str:
        return NO_GATE_RESULT

    def _ask(self, call: ToolCall) -> dict[str, Any]:
        args = AskUserQuestionInput.model_validate(call.args).model_dump()
        return {"args": args, "kind": "question", "source": "ask_user", "reason": None}

    def _told(self, call: ToolCall, approval_id: str, outcome: Mapping[str, Any] | str) -> Refused:
        try:
            questions = AskUserQuestionInput.model_validate(call.args).questions
        except ValidationError:
            questions = []
        result = QuestionResult.of(questions, outcome)
        if result.answered is not None:
            about = {"approval_id": approval_id, "tool_call_id": call.id}
            emit(EventType.QUESTION_ANSWERED, {**about, **result.answered})
        return _said(call, result.text, failed=result.failed)


class TakeoverGate(_PersonGate):
    tool = REQUEST_TAKEOVER

    def _nobody(self) -> str:
        return NO_GATE

    def _ask(self, call: ToolCall) -> dict[str, Any]:
        ask = TakeoverAsk.parse(call.args)
        return {
            "args": ask.model_dump(),
            "kind": "takeover",
            "source": "browser",
            "reason": ask.reason,
        }

    def _told(self, call: ToolCall, approval_id: str, outcome: Mapping[str, Any] | str) -> Refused:
        given = {"status": outcome} if isinstance(outcome, str) else outcome
        text, failed = TakeoverResult.of(given)
        event: dict[str, Any] = {
            "approval_id": approval_id,
            "tool_call_id": call.id,
            "decision": given.get("status"),
        }
        if note := str(given.get("feedback") or "").strip():
            event["note"] = note
        if isinstance(login := given.get("login"), Mapping):
            event["login"] = dict(login)
        emit(EventType.TAKEOVER_SETTLED, event)
        return _said(call, text, failed=failed)


def _said(call: ToolCall, text: str, *, failed: bool) -> Refused:
    outcome = Outcome.NOT_RUN if failed else Outcome.DONE
    return Refused(CallResult(call.id, call.name, text, outcome))
