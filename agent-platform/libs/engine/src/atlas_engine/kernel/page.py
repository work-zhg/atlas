from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from datetime import UTC, datetime
from typing import Any

from atlas_engine.contracts.calls import CallResult, ToolCall
from atlas_engine.contracts.events import Answer, EventType, Thinking
from atlas_engine.contracts.model import (
    BlockPiece,
    CallPiece,
    Piece,
    Retracted,
    TextPiece,
    ThinkingPiece,
    Usage,
)
from atlas_engine.contracts.tool_names import SUBAGENT_TOOL
from atlas_engine.kernel.emit import emit
from atlas_engine.kernel.gates.delegate import task_brief
from atlas_engine.kernel.tools.todo import TODO_STATE

__all__ = ["PageWriter", "preview_args"]

_PREVIEW = 200
_ARGS_PREVIEW = 120
_ARG_PREVIEW = 60

type Sent = tuple[EventType, dict[str, Any]]


def _utcnow() -> datetime:
    return datetime.now(UTC)


class PageWriter:
    def __init__(
        self,
        *,
        mcp: Mapping[str, tuple[str, str]] | None = None,
        observe: Callable[[EventType, Mapping[str, Any]], Iterable[Sent]] | None = None,
        clock: Callable[[], datetime] = _utcnow,
    ) -> None:
        self._mcp = mcp or {}
        self._observe = observe
        self._clock = clock
        self._answer = Answer()
        self._thinking = Thinking()
        self._asked_at = clock()
        self._thinking_from = 0
        self._closed: set[int] = set()
        self._spoke = False
        self._thought = False
        self._step = ""
        self._usage: dict[str, int] = {}

    @property
    def text(self) -> str:
        return self._answer.text

    @property
    def step_text(self) -> str:
        return self._step

    def content(self) -> list[dict[str, str]]:
        return self._answer.content()

    def usage(self) -> dict[str, Any]:
        return {**self._usage, "thinking_occurred": self._thought} if self._usage else {}

    def asking(self) -> None:
        self._answer.seal()
        self._asked_at = self._clock()
        self._thinking_from = self._thinking.block
        self._closed.clear()
        self._spoke = False
        self._step = ""

    def piece(self, piece: Piece) -> None:
        now = self._clock()
        match piece:
            case ThinkingPiece(text=text) if text:
                self._begin_thinking()
                self._send(self._thinking.add(text, now))
            case BlockPiece(index=index, block=block) if index not in self._closed:
                if block.get("type") == "redacted_thinking" or block.get("signature"):
                    self._closed.add(index)
                    self._begin_thinking()
                    self._send(self._thinking.seal(now))
            case TextPiece(text=text) if text:
                self._speak(now)
                self._answer.append(text)
                self._step += text
                emit(EventType.MESSAGE_DELTA, {"text": text, "block": self._answer.index})
            case CallPiece():
                self._speak(now)
            case Retracted(reason=reason, attempt=attempt):
                self.retract(reason, attempt=attempt)

    def retract(self, reason: str, *, attempt: int = 0) -> None:
        shown = self._step or self._thinking.active or self._thinking.block > self._thinking_from
        self._thinking.retract(self._thinking_from)
        self._closed.clear()
        self._answer.retract()
        self._step, self._spoke, self._asked_at = "", False, self._clock()
        if shown:
            emit(
                EventType.MESSAGE_RETRACTED,
                {
                    "block": self._answer.index,
                    "thinking_from": self._thinking_from,
                    "reason": reason,
                    "attempt": attempt,
                },
            )

    def recall(self, text: str) -> None:
        self._answer.append(text)

    def seal(self) -> None:
        self._send(self._thinking.seal(self._clock()))

    def answered(self, spent: Usage) -> None:
        self.seal()
        for key, value in {**spent.to_json(), "steps": 1}.items():
            self._usage[key] = self._usage.get(key, 0) + value

    def opened(self, calls: Sequence[ToolCall]) -> None:
        if calls:
            self._answer.seal()
        for call in calls:
            if call.name == SUBAGENT_TOOL:
                emit(EventType.SUBAGENT_STARTED, _subagent(call))
                continue
            shown: dict[str, Any] = {
                "call_id": call.id,
                "name": call.name,
                "args": call.args,
                "args_preview": preview_args(call.args),
            }
            if (origin := self._mcp.get(call.name)) is not None:
                shown.update(source="mcp", server=origin[0], tool=origin[1])
            self._tell(EventType.TOOL_STARTED, shown)

    def done(self, result: CallResult, state: Mapping[str, Any]) -> None:
        data: dict[str, Any] = {
            "call_id": result.call_id,
            "name": result.name,
            "status": "error" if result.is_error else "success",
            "outcome": result.outcome.value,
            "result": result.text,
            "result_preview": result.text[:_PREVIEW],
        }
        if result.denied_reason:
            data["error_kind"] = "auto_mode_denied"
            data["denied_reason"] = result.denied_reason
        if isinstance(result.artifact, dict):
            data["artifact"] = result.artifact
        if result.name == SUBAGENT_TOOL:
            about = {"subagent_run_id": result.call_id, "failed": result.is_error}
            emit(EventType.SUBAGENT_FINISHED, {**about, **data})
        else:
            self._tell(EventType.TOOL_FAILED if result.is_error else EventType.TOOL_COMPLETED, data)
        if (todos := state.get(TODO_STATE)) is not None:
            emit(EventType.TODOS_UPDATED, {"todos": todos})

    def _tell(self, kind: EventType, data: dict[str, Any]) -> None:
        emit(kind, data)
        if self._observe is not None:
            self._send(self._observe(kind, data))

    def _begin_thinking(self) -> None:
        self._thought = True
        if not self._spoke:
            self._thinking.begin(self._asked_at)

    def _speak(self, now: datetime) -> None:
        self._send(self._thinking.seal(now))
        self._spoke = True

    def _send(self, events: Iterable[Sent]) -> None:
        for kind, data in events:
            emit(kind, data)


def _subagent(call: ToolCall) -> dict[str, Any]:
    return {
        "subagent_run_id": call.id,
        "name": str(call.args.get("subagent_type") or ""),
        "title": str(call.args.get("description") or ""),
        "task": task_brief(call.args),
    }


def preview_args(args: Any, limit: int = _ARGS_PREVIEW) -> str:
    if isinstance(args, dict):
        return " ".join(f"{key}={_short(value)}" for key, value in args.items())[:limit]
    return str(args)[:limit]


def _short(value: Any) -> str:
    text = (value if isinstance(value, str) else str(value)).replace("\n", " ")
    return text if len(text) <= _ARG_PREVIEW else text[: _ARG_PREVIEW - 1] + "…"
