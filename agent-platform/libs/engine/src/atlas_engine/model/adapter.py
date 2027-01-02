from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

from atlas_base.sse import SSEEvent

from atlas_engine.contracts.model import ModelRequest, ModelTraits, Piece, StopReason, Usage

__all__ = ["CallSettings", "Ending", "PieceReader", "ProtocolAdapter", "StreamFailed", "count"]


@dataclass(frozen=True)
class CallSettings:
    traits: ModelTraits
    max_output: int
    params: Mapping[str, Any] = field(default_factory=dict)
    cache: bool = True
    cache_ttl: str = "5m"


@dataclass(frozen=True)
class Ending:
    stop: StopReason | None
    raw_stop: str
    usage: Usage
    model: str


class StreamFailed(Exception):
    def __init__(self, body: Mapping[str, Any]) -> None:
        super().__init__(str(body)[:2000])
        self.body = body


class PieceReader(Protocol):
    def feed(self, event: SSEEvent) -> Sequence[Piece]: ...

    def close(self) -> Sequence[Piece]: ...

    def ending(self) -> Ending: ...


class ProtocolAdapter(Protocol):
    @property
    def mark(self) -> str: ...

    @property
    def path(self) -> str: ...

    def headers(
        self, key: str, request: ModelRequest, settings: CallSettings
    ) -> dict[str, str]: ...

    def body(self, request: ModelRequest, settings: CallSettings) -> dict[str, Any]: ...

    def reader(self) -> PieceReader: ...

    def category(self, body: Any) -> str | None: ...


def count(source: Any, *path: str) -> int:
    for key in path:
        source = source.get(key) if isinstance(source, Mapping) else None
    return source if isinstance(source, int) and not isinstance(source, bool) else 0
