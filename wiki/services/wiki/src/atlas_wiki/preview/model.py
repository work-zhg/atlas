from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from enum import StrEnum
from typing import Any

from atlas_base import dump_all, load_all

__all__ = ["Preview", "PreviewState", "Sheet", "View"]


class PreviewState(StrEnum):
    READY = "ready"
    RUNNING = "running"
    FAILED = "failed"


class View(StrEnum):
    TEXT = "text"
    PDF = "pdf"
    SHEETS = "sheets"
    IMAGE = "image"
    NONE = "none"


@dataclass(frozen=True)
class Sheet:
    name: str
    rows: Sequence[Sequence[str]]
    truncated: bool


@dataclass(frozen=True)
class Preview:
    state: PreviewState
    view: View
    text: str | None = None
    sheets: Sequence[Sheet] | None = None
    truncated: bool = False
    reason: str | None = None

    @classmethod
    def failed(cls, view: View, reason: str) -> Preview:
        return cls(PreviewState.FAILED, view, reason=reason)

    @classmethod
    def running(cls, view: View) -> Preview:
        return cls(PreviewState.RUNNING, view)

    def dump(self) -> bytes:
        return json.dumps(dump_all(asdict(self)), ensure_ascii=False).encode()

    @classmethod
    def load(cls, raw: bytes) -> Preview:
        body: dict[str, Any] = load_all(json.loads(raw))
        sheets = body.pop("sheets")
        return cls(
            state=PreviewState(body.pop("state")),
            view=View(body.pop("view")),
            sheets=None if sheets is None else [Sheet(**s) for s in sheets],
            **body,
        )
