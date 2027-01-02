from __future__ import annotations

from collections.abc import AsyncIterator, Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Protocol
from uuid import UUID

from .calls import ToolCall, calls_in
from .ledger import Blocks, Entry, EntryKind, ToolDefinition, text_of

__all__ = [
    "BlockPiece",
    "CallPiece",
    "Model",
    "ModelObserver",
    "ModelRequest",
    "ModelTraits",
    "Piece",
    "Redials",
    "Reply",
    "Retracted",
    "StopReason",
    "TextPiece",
    "ThinkingPiece",
    "Usage",
    "user_says",
]


class StopReason(StrEnum):
    END = "end"
    TOOLS = "tools"
    MAX_OUTPUT = "max_output"
    WINDOW_FULL = "window_full"
    REFUSED = "refused"


@dataclass(frozen=True)
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read: int = 0
    cache_creation: int = 0
    thinking_tokens: int = 0

    @property
    def prompt(self) -> int:
        return self.input_tokens + self.cache_read + self.cache_creation

    @property
    def context(self) -> int:
        return self.prompt + self.output_tokens

    @property
    def fresh(self) -> int:
        return self.input_tokens + self.cache_creation + self.output_tokens

    def plus(self, other: Usage) -> Usage:
        return Usage(
            self.input_tokens + other.input_tokens,
            self.output_tokens + other.output_tokens,
            self.cache_read + other.cache_read,
            self.cache_creation + other.cache_creation,
            self.thinking_tokens + other.thinking_tokens,
        )

    def to_json(self) -> dict[str, int]:
        return {
            "input_tokens": self.prompt,
            "output_tokens": self.output_tokens,
            "total_tokens": self.context,
            "cache_read": self.cache_read,
            "cache_creation": self.cache_creation,
            "thinking_tokens": self.thinking_tokens,
        }


@dataclass(frozen=True)
class TextPiece:
    index: int
    text: str


@dataclass(frozen=True)
class ThinkingPiece:
    index: int
    text: str


@dataclass(frozen=True)
class BlockPiece:
    index: int
    block: dict[str, Any]


@dataclass(frozen=True)
class CallPiece:
    index: int
    id: str = ""
    name: str = ""
    args: str = ""


@dataclass(frozen=True)
class Retracted:
    reason: str
    attempt: int


type Piece = TextPiece | ThinkingPiece | BlockPiece | CallPiece | Retracted


@dataclass(frozen=True)
class Reply:
    content: Blocks
    stop: StopReason
    usage: Usage = field(default_factory=Usage)
    model: str = ""
    protocol: str = ""
    spent: Usage = field(default_factory=Usage)

    @property
    def calls(self) -> tuple[ToolCall, ...]:
        return calls_in(self.content)

    @property
    def text(self) -> str:
        return text_of(self.content)

    def entry(self, model: str, *, run_id: str = "") -> Entry:
        return Entry(
            EntryKind.REPLY, self.content, protocol=self.protocol, model=model, run_id=run_id
        )


@dataclass
class Redials:
    left: int = 3

    def take(self) -> bool:
        self.left -= 1
        return self.left >= 0


@dataclass(frozen=True)
class ModelRequest:
    entries: Sequence[Entry]
    system: str = ""
    tools: Sequence[ToolDefinition] = ()
    max_output: int | None = None
    redials: Redials = field(default_factory=Redials)


@dataclass(frozen=True)
class ModelTraits:
    name: str
    protocol: str = ""
    context_window: int = 0
    max_output: int = 0
    vision: bool = True
    inline_notes: bool = False
    inline_tools: bool = False


class Model(Protocol):
    @property
    def traits(self) -> ModelTraits: ...

    def stream(self, request: ModelRequest) -> AsyncIterator[Piece | Reply]: ...

    async def ask(self, request: ModelRequest) -> Reply: ...


class ModelObserver(Protocol):
    def started(
        self, call_id: UUID, *, model: str, messages: list[dict[str, Any]] | None
    ) -> None: ...

    def finished(
        self,
        call_id: UUID,
        *,
        usage: Mapping[str, int],
        message: dict[str, Any] | None,
        response_model: str | None,
        stop_reason: str | None,
    ) -> None: ...

    def failed(self, call_id: UUID, error: BaseException) -> None: ...


def user_says(content: str | Blocks) -> Entry:
    blocks: Blocks = [{"type": "text", "text": content}] if isinstance(content, str) else content
    return Entry(EntryKind.USER, blocks)
