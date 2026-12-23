"""ScanReport：每层检查的结果、审查结论、之后重新检查的记录（存进 scan_result 列）。

能存下来的，归档安全和结构两层一定是过了的：不过的上传直接被拒，不留记录。
"""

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
    #: 技能市场的包不比描述：没有这一层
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
        """规则升级后重新检查：只追加，不改当时的结果。"""
        entry = {"at": at.isoformat(), "by": by, "content": content.as_json()}
        return replace(self, history=(*self.history, entry))
