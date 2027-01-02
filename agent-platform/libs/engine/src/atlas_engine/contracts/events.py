from __future__ import annotations

import json
from collections.abc import Callable
from datetime import datetime
from enum import StrEnum
from typing import Any, Literal, NotRequired, TypedDict
from uuid import UUID

from atlas_base import dump_all, load_all, localize_all
from pydantic import BaseModel, Field, field_serializer
from pydantic_core import to_jsonable_python


class EventType(StrEnum):
    RUN_STARTED = "run.started"
    RUN_FINISHED = "run.finished"
    RUN_FAILED = "run.failed"
    RUN_CANCELLED = "run.cancelled"
    RUN_SUSPENDED = "run.suspended"
    RUN_RESUMED = "run.resumed"

    THINKING_DELTA = "thinking.delta"
    THINKING_COMPLETED = "thinking.completed"
    MESSAGE_DELTA = "message.delta"
    MESSAGE_COMPLETED = "message.completed"
    MESSAGE_RETRACTED = "message.retracted"
    INPUT_TAKEN = "input.taken"

    TODOS_UPDATED = "todos.updated"
    TOOL_STARTED = "tool.started"
    TOOL_UPDATED = "tool.updated"
    TOOL_COMPLETED = "tool.completed"
    TOOL_FAILED = "tool.failed"

    SUBAGENT_STARTED = "subagent.started"
    SUBAGENT_STEP = "subagent.step"
    SUBAGENT_FINISHED = "subagent.finished"

    FILE_WRITTEN = "file.written"
    FILE_DELETED = "file.deleted"

    USAGE_UPDATED = "usage.updated"
    APPROVAL_REQUIRED = "approval.required"
    QUESTION_ANSWERED = "question.answered"
    TAKEOVER_SETTLED = "takeover.settled"

    CONTEXT_COMPACTED = "context.compacted"
    CONTEXT_CLEARED = "context.cleared"
    CONTEXT_USAGE = "context.usage"
    SESSION_LOST = "session.lost"
    STAGE_STARTED = "stage.started"
    STAGE_COMPLETED = "stage.completed"
    AGENT_MODE = "agent.mode"
    TITLE_GENERATED = "thread.title_generated"

    SKILL_LOADED = "skill.loaded"
    SKILL_SKIPPED = "skill.skipped"
    MCP_TOOL_DRIFT = "mcp.tool_drift"
    MCP_TOOL_SKIPPED = "mcp.tool_skipped"
    KNOWLEDGE_SKIPPED = "knowledge.skipped"
    MEMORY_SKIPPED = "memory.skipped"
    MODEL_DEPRECATED = "model.deprecated"


TERMINAL_EVENTS: frozenset[EventType] = frozenset(
    {
        EventType.RUN_FINISHED,
        EventType.RUN_FAILED,
        EventType.RUN_CANCELLED,
    }
)

SEGMENT_END_EVENTS: frozenset[EventType] = TERMINAL_EVENTS | {EventType.RUN_SUSPENDED}


type UsageBasis = Literal["usage", "estimate", "cli"]


class ContextThresholds(TypedDict):
    """到多少 token 清旧的工具结果、压缩。"""

    clear: int
    compact: int


class ContextComposition(TypedDict):
    """上下文里各部分占多少 token（估算）。"""

    system: int
    tools: int
    summary: int
    conversation: int
    tool_results: int
    attachments: int


class ContextUsage(TypedDict):
    """context.usage 事件的内容。CLI 智能体自己管上下文，只有前四项。"""

    tokens: int
    basis: UsageBasis
    context_window: int
    effective_window: int
    window_assumed: NotRequired[bool]
    input_tokens: NotRequired[int]
    output_tokens: NotRequired[int]
    thresholds: NotRequired[ContextThresholds]
    composition: NotRequired[ContextComposition]


class TraceEvent(BaseModel):
    model_config = {"frozen": True}

    seq: int = Field(ge=1, description="run 内单调递增")
    thread_seq: int = Field(default=0, ge=0, description="thread 内单调递增，thread 流的游标")
    run_id: UUID
    ts: datetime
    type: EventType
    depth: int = Field(default=0, ge=0, description="0=主 agent，1=子 agent，前端缩进用")
    data: dict[str, Any] = Field(default_factory=dict)
    source_seq: int | None = Field(default=None, exclude=True)

    @field_serializer("data")
    def _shown(self, data: dict[str, Any]) -> dict[str, Any]:
        return localize_all(data)

    def to_store(self) -> str:
        kept = self.model_dump(mode="json", exclude={"data"})
        return json.dumps({**kept, "data": to_jsonable_python(dump_all(self.data))})

    @classmethod
    def from_store(cls, saved: str | bytes) -> TraceEvent:
        event = cls.model_validate_json(saved)
        return event.model_copy(update={"data": load_all(event.data)})

    @property
    def is_terminal(self) -> bool:
        return self.type in TERMINAL_EVENTS

    @property
    def ends_segment(self) -> bool:
        return self.type in SEGMENT_END_EVENTS

    def stamped(self, thread_seq: int) -> TraceEvent:
        return self.model_copy(update={"thread_seq": thread_seq})

    def received_at(self, source_seq: int | None) -> TraceEvent:
        return self.model_copy(update={"source_seq": source_seq})

    def to_sse(self, *, thread_cursor: bool = False) -> str:
        payload = self.model_dump_json()
        cursor = self.thread_seq if thread_cursor else self.seq
        return f"id: {cursor}\nevent: {self.type.value}\ndata: {payload}\n\n"


class Answer:
    def __init__(self) -> None:
        self._blocks: list[str] = [""]

    @property
    def index(self) -> int:
        return len(self._blocks) - 1

    def append(self, delta: str) -> None:
        self._blocks[-1] += delta

    def seal(self) -> None:
        if self._blocks[-1]:
            self._blocks.append("")

    def retract(self) -> None:
        self._blocks[-1] = ""

    @property
    def text(self) -> str:
        return "".join(self._blocks)

    def content(self) -> list[dict[str, str]]:
        blocks = [{"type": "text", "text": b} for b in self._blocks if b]
        return blocks or [{"type": "text", "text": ""}]


class Thinking:
    FLUSH_CHARS = 64
    FLUSH_S = 0.05

    def __init__(self) -> None:
        self._block = 0
        self._started: datetime | None = None
        self._had_text = False
        self._pending = ""
        self._flushed_at: datetime | None = None

    @property
    def active(self) -> bool:
        return self._started is not None

    @property
    def block(self) -> int:
        return self._block

    def retract(self, block: int) -> None:
        self._block, self._started, self._had_text = block, None, False
        self._pending, self._flushed_at = "", None

    def add(self, delta: str, now: datetime) -> list[tuple[EventType, dict[str, Any]]]:
        if not delta:
            return []
        if self._started is None:
            self._started = now
        self._pending += delta
        first = not self._had_text
        self._had_text = True
        waited = (
            self._flushed_at is None or (now - self._flushed_at).total_seconds() >= self.FLUSH_S
        )
        if first or waited or len(self._pending) >= self.FLUSH_CHARS:
            return self._flush(now)
        return []

    def begin(self, started_at: datetime) -> None:
        if self._started is None:
            self._started = started_at

    def seal(self, now: datetime) -> list[tuple[EventType, dict[str, Any]]]:
        if self._started is None:
            return []
        out = self._flush(now)
        ms = max(0, int((now - self._started).total_seconds() * 1000))
        out.append(
            (
                EventType.THINKING_COMPLETED,
                {"block": self._block, "duration_ms": ms, "redacted": not self._had_text},
            )
        )
        self._block += 1
        self._started = None
        self._had_text = False
        self._flushed_at = None
        return out

    def recall(self, event: TraceEvent) -> None:
        block = int(event.data.get("block") or 0)
        if event.type is EventType.THINKING_COMPLETED:
            self._block, self._started, self._had_text = block + 1, None, False
        elif event.type is EventType.THINKING_DELTA:
            self._block, self._had_text = block, True
            self._started = self._started or event.ts

    def _flush(self, now: datetime) -> list[tuple[EventType, dict[str, Any]]]:
        if not self._pending:
            return []
        data = {"text": self._pending, "block": self._block}
        self._pending = ""
        self._flushed_at = now
        return [(EventType.THINKING_DELTA, data)]


class EventFactory:
    def __init__(
        self,
        run_id: UUID,
        clock: Callable[[], datetime],
        *,
        start_seq: int = 0,
        base_depth: int = 0,
    ) -> None:
        self._run_id = run_id
        self._clock = clock
        self._seq = start_seq
        self._base_depth = base_depth

    def make(
        self, type_: EventType, data: dict[str, Any] | None = None, depth: int = 0
    ) -> TraceEvent:
        self._seq += 1
        return TraceEvent(
            seq=self._seq,
            run_id=self._run_id,
            ts=self._clock(),
            type=type_,
            depth=self._base_depth + depth,
            data=data or {},
        )
