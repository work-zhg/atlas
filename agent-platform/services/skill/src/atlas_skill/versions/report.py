from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime
from typing import Any

from ..check.scanner import LayerResult

__all__ = ["ScanReport"]

_PASS = LayerResult().as_json()


@dataclass(frozen=True)
class ScanReport:
    content: dict[str, Any]
    similarity: dict[str, Any] | None = None
    archive: dict[str, Any] | None = None
    structure: dict[str, Any] | None = None
    review: dict[str, Any] | None = None
    history: tuple[dict[str, Any], ...] = ()

    @classmethod
    def of(cls, content: LayerResult, similarity: LayerResult | None = None) -> ScanReport:
        return cls(
            content=content.as_json(),
            similarity=similarity.as_json() if similarity else None,
            archive=_PASS,
            structure=_PASS,
        )

    @classmethod
    def from_json(cls, raw: dict[str, Any]) -> ScanReport:
        return cls(
            content=raw.get("content") or {},
            similarity=raw.get("similarity"),
            archive=raw.get("archive"),
            structure=raw.get("structure"),
            review=raw.get("review"),
            history=tuple(raw.get("history") or ()),
        )

    def as_json(self) -> dict[str, Any]:
        out = {
            "archive": self.archive,
            "structure": self.structure,
            "content": self.content,
            "similarity": self.similarity,
        }
        return {k: v for k, v in out.items() if v is not None} | {
            "review": self.review,
            "history": list(self.history),
        }

    def reviewed(self, result: str, by: str, at: datetime, note: str | None = None) -> ScanReport:
        verdict = {"result": result, "by": by, "at": at.isoformat()}
        return replace(self, review=verdict | ({"note": note} if note is not None else {}))

    def rescanned(self, content: LayerResult, by: str, at: datetime) -> ScanReport:
        entry = {"at": at.isoformat(), "by": by, "content": content.as_json()}
        return replace(self, history=(*self.history, entry))
