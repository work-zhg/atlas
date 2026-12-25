from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol

from ..schema import Chunk, Corpus

__all__ = ["IngestReport", "KbHandle", "Platform"]


@dataclass
class KbHandle:
    platform: str
    kb_id: str
    name: str
    reused: bool = False
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass
class IngestReport:
    documents: int
    failed: list[str]
    seconds: float


class Platform(Protocol):
    name: str

    async def describe(self) -> dict[str, Any]: ...

    async def ingest(self, corpus: Corpus, ingest: dict[str, Any]) -> KbHandle: ...

    async def wait_ready(self, kb: KbHandle, *, timeout_s: float) -> IngestReport: ...

    async def retrieve(
        self, kb: KbHandle, question: str, *, top_k: int, retrieval: dict[str, Any]
    ) -> list[Chunk]: ...

    async def cleanup(self, kb: KbHandle) -> None: ...

    async def aclose(self) -> None: ...
