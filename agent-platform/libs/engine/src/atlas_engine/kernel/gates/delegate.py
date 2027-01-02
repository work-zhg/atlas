from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel, Field

from atlas_engine.contracts import SubAgentSpawner
from atlas_engine.contracts.calls import CallResult, Outcome, ToolCall
from atlas_engine.contracts.errors import EngineError
from atlas_engine.contracts.permission import ToolEffect
from atlas_engine.contracts.tool_names import SUBAGENT_TOOL
from atlas_engine.contracts.tools import OnBreak, ToolSpec
from atlas_engine.kernel.gates.base import PASS, Gate, Held, Refused, Ruling, refuse
from atlas_engine.kernel.gates.people import handled_by_gate
from atlas_engine.kernel.turn import Turn

__all__ = ["Delegate", "DelegateGate", "task_brief", "task_tool"]

logger = logging.getLogger(__name__)

_BUSY = (
    "{name} 正在做这一批里的另一件事，它只有一个会话，不能同时做两件，这件没有派出去。"
    "把两件合成一件再派，或者等它做完。"
)


@dataclass(frozen=True)
class Delegate:
    name: str
    description: str
    session_mode: Literal["persistent", "ephemeral"] = "persistent"


class TaskToolSchema(BaseModel):
    description: str = Field(
        description="A short (3-5 word) description of the task, shown to the user as a title."
    )

    prompt: str = Field(
        description=(
            "The complete task brief for the subagent. The subagent has NOT seen this "
            "conversation: "
            "this text is the only input it gets. Include every requirement, constraint "
            "and piece of "
            "context it needs, and the expected output."
        )
    )

    subagent_type: str = Field(
        description=(
            "The type of subagent to use. Must be one of the available agent types listed "
            "in the tool description."
        )
    )

    fresh: bool = Field(
        default=False,
        description=(
            "Only meaningful for [persistent] subagents: start from a clean context "
            "instead of resuming its session. Default false: a persistent subagent "
            "remembers what you asked it before, which is usually what you want. Set true "
            "only when the previous exchange sent it down a wrong path. [ephemeral] "
            "subagents always start fresh, so this flag has no effect on them."
        ),
    )


SESSION_TASK_TOOL_DESCRIPTION = """Delegate a complex, multi-step task to a subagent. It works in its own session with its own context window; only its final report comes back to you.

Available agent types (with session mode) and what they do:
{available_agents}

Session modes:
- [persistent] The subagent keeps one session and **remembers your previous delegations to it**. Refer back to earlier work and supply only what is new. Its session is serial: call the same persistent subagent at most once in one turn; a second call in the same turn is refused. Merge the two tasks into one brief, or wait for the first report. Pass fresh=true to discard its session when the previous exchange led it astray.
- [ephemeral] Every call starts a brand-new session with zero context, and nothing is remembered afterwards. You may call the same ephemeral subagent several times in one turn; the calls run in parallel (e.g. investigate several options at once).

Writing the brief — the subagent has not seen this conversation. Brief it like a smart colleague who just walked into the room:
- State the goal and the purpose, so it can calibrate depth ("this feeds a PR description — focus on user-facing changes"; "I need this to plan an implementation — report file paths and signatures").
- Say what you already know or have ruled out, so it does not redo it.
- Be concrete: paths, names, numbers. For a lookup hand over the exact command; for an investigation hand over the question rather than prescribed steps.
- Say whether it should create or modify things, or only research and report.
- Say what shape and length of report you want ("a punch list, under 200 words").
- **Never delegate understanding.** Do not write "based on your findings, fix it" or "implement what the research suggests". Read earlier reports yourself and write a brief that proves you understood: what to change, where, and why.

Usage notes:
- Delegation costs a full agent run. Use it when the task is genuinely multi-step or needs its own context window, not to save a couple of tool calls.
- Different subagents, or the same [ephemeral] subagent, can be called in parallel within one turn.
- The report is not shown to the user; relay what matters yourself.
- The result ends with a <subagent .../> line (status, tokens, tool calls, duration). If the subagent failed or was stopped, its last partial output is included — verify it before relying on it."""  # noqa: E501


def task_brief(args: Mapping[str, Any]) -> str:
    return str(args.get("prompt") or args.get("description") or "")


def task_tool(delegates: Sequence[Delegate]) -> ToolSpec:
    listed = "\n".join(f"- {d.name} [{d.session_mode}]: {d.description}" for d in delegates)
    return ToolSpec(
        name=SUBAGENT_TOOL,
        description=SESSION_TASK_TOOL_DESCRIPTION.format(available_agents=listed),
        parameters=TaskToolSchema,
        call=handled_by_gate,
        effect=ToolEffect.DELEGATE,
        on_break=OnBreak.RERUN,
        timeout_s=None,
    )


class DelegateGate(Gate):
    last = True

    def __init__(self, delegates: Sequence[Delegate], spawner: SubAgentSpawner) -> None:
        self._delegates = {delegate.name: delegate for delegate in delegates}
        self._spawner = spawner

    async def admit(self, turn: Turn, call: ToolCall) -> Ruling:
        if call.name != SUBAGENT_TOOL:
            return PASS
        wait = turn.waits.get(call.id)
        if wait is not None and wait.get("reason") == "subagent":
            report = turn.decisions.get(str(wait.get("token") or ""))
            return Held(wait, blocks=False) if report is None else _reported(call, report)
        name = str(call.args.get("subagent_type") or "")
        if (delegate := self._delegates.get(name)) is None:
            allowed = ", ".join(f"`{known}`" for known in self._delegates)
            return refuse(call, f"SubAgent {name!r} 不存在，可用的是：{allowed}")
        if self._shares_session(turn, call, delegate):
            return refuse(call, _BUSY.format(name=name))
        try:
            child = await self._spawner.spawn(
                name,
                task_brief(call.args),
                call_id=call.id,
                fresh=bool(call.args.get("fresh")),
                approval_mode=turn.state.get("approval_mode"),
            )
        except EngineError as exc:
            return refuse(call, f"没有派给 {name}：{exc.message}", outcome=Outcome.FAILED)
        return Held({"reason": "subagent", "token": child}, blocks=False)

    def _shares_session(self, turn: Turn, call: ToolCall, delegate: Delegate) -> bool:
        if delegate.session_mode != "persistent":
            return False
        return any(
            record.call.name == SUBAGENT_TOOL
            and record.call.position < call.position
            and record.call.args.get("subagent_type") == delegate.name
            and record.result is None
            for record in turn.batch
        )


def _reported(call: ToolCall, report: Any) -> Refused:
    given = report if isinstance(report, Mapping) else {"text": report}
    outcome = Outcome.FAILED if given.get("failed") else Outcome.DONE
    return Refused(CallResult(call.id, call.name, str(given.get("text") or ""), outcome))
