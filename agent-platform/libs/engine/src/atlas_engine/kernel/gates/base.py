from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from atlas_engine.contracts.calls import CallResult, Outcome, ToolCall
from atlas_engine.contracts.events import EventType
from atlas_engine.contracts.suspension import Wait
from atlas_engine.kernel.emit import emit
from atlas_engine.kernel.turn import Turn

__all__ = [
    "PASS",
    "Gate",
    "GateStack",
    "Held",
    "Pass",
    "Refused",
    "Ruling",
    "ask_event",
    "refuse",
]


@dataclass(frozen=True)
class Pass:
    args: dict[str, Any] | None = None


@dataclass(frozen=True)
class Refused:
    result: CallResult
    state: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Held:
    wait: Wait
    blocks: bool = True


type Ruling = Pass | Refused | Held

PASS = Pass()


def refuse(
    call: ToolCall,
    text: str,
    *,
    outcome: Outcome = Outcome.NOT_RUN,
    denied_reason: str | None = None,
) -> Refused:
    return Refused(CallResult(call.id, call.name, text, outcome, denied_reason=denied_reason))


class Gate:
    last = False

    async def before_step(self, turn: Turn) -> None:
        return None

    async def admit(self, turn: Turn, call: ToolCall) -> Ruling:
        return PASS

    async def dress(self, turn: Turn, call: ToolCall, result: CallResult) -> CallResult:
        return result

    async def gather(self, turn: Turn, results: Sequence[CallResult]) -> Sequence[CallResult]:
        return results

    async def settled(self, turn: Turn, results: Sequence[CallResult]) -> None:
        return None


class GateStack:
    def __init__(self, gates: Sequence[Gate]) -> None:
        self._gates = tuple(gates)

    async def before_step(self, turn: Turn) -> None:
        # 逐个：关卡有先后，后面的要看到前面改过的
        for gate in self._gates:
            await gate.before_step(turn)

    async def admit(self, turn: Turn, call: ToolCall) -> Ruling:
        return await self._through(turn, call, last=False)

    async def enter(self, turn: Turn, call: ToolCall) -> Ruling:
        return await self._through(turn, call, last=True)

    async def _through(self, turn: Turn, call: ToolCall, *, last: bool) -> Ruling:
        passed = PASS
        # 逐个：外层先拦，拦下了就不问里层
        for gate in (gate for gate in self._gates if gate.last is last):
            ruling = await gate.admit(turn, call)
            if not isinstance(ruling, Pass):
                return ruling
            if ruling.args is not None:
                passed = ruling
        return passed

    async def dress(self, turn: Turn, call: ToolCall, result: CallResult) -> CallResult:
        # 逐个：里层先收拾，外层看到的是收拾过的
        for gate in reversed(self._gates):
            result = await gate.dress(turn, call, result)
        return result

    async def gather(self, turn: Turn, results: Sequence[CallResult]) -> Sequence[CallResult]:
        # 逐个：里层先收拾，外层看到的是收拾过的
        for gate in reversed(self._gates):
            results = await gate.gather(turn, results)
        return results

    async def settled(self, turn: Turn, results: Sequence[CallResult]) -> None:
        # 逐个：关卡有先后
        for gate in self._gates:
            await gate.settled(turn, results)


def ask_event(
    call: ToolCall,
    *,
    approval_id: str,
    args: dict[str, Any],
    kind: str,
    source: str,
    reason: str | None,
    execution_modes: Sequence[str] | None = None,
    ordered: bool = False,
) -> None:
    event: dict[str, Any] = {
        "approval_id": approval_id,
        "tool_name": call.name,
        "tool_call_id": call.id,
        "args": args,
        "reason": reason,
        "approval_kind": kind,
        "source": source,
        "accepts_feedback": True,
        "ordered": ordered,
    }
    if execution_modes is not None:
        event["execution_modes"] = list(execution_modes)
    emit(EventType.APPROVAL_REQUIRED, event)
