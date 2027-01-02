from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any
from uuid import uuid4

from .ledger import Blocks, Entry, EntryKind, text_of

__all__ = [
    "CallRecord",
    "CallResult",
    "CallStatus",
    "FileVersion",
    "Outcome",
    "ToolCall",
    "ToolContent",
    "calls_in",
    "new_call_id",
    "results_entry",
    "with_own_ids",
]

type ToolContent = str | Blocks

_ID_CHARS = 96


class Outcome(StrEnum):
    DONE = "done"
    FAILED = "failed"
    NOT_RUN = "not_run"
    UNKNOWN = "unknown"


class CallStatus(StrEnum):
    OPEN = "open"
    STARTED = "started"
    DONE = "done"


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    args: dict[str, Any] = field(default_factory=dict)
    broken: str = ""
    position: int = 0


@dataclass(frozen=True)
class FileVersion:
    path: str
    version: str

    def to_json(self) -> dict[str, str]:
        return {"path": self.path, "version": self.version}


@dataclass(frozen=True)
class CallResult:
    call_id: str
    name: str
    content: ToolContent
    outcome: Outcome = Outcome.DONE
    artifact: Any = None
    denied_reason: str | None = None
    file: FileVersion | None = None
    unreachable: bool = False

    @property
    def is_error(self) -> bool:
        return self.outcome is not Outcome.DONE

    @property
    def text(self) -> str:
        return self.content if isinstance(self.content, str) else text_of(self.content)

    def to_block(self) -> dict[str, Any]:
        block: dict[str, Any] = {
            "type": "tool_result",
            "tool_use_id": self.call_id,
            "content": self.content,
            "is_error": self.is_error,
            "atlas_name": self.name,
            "outcome": self.outcome.value,
        }
        if self.denied_reason:
            block["denied_reason"] = self.denied_reason
        if self.file is not None:
            block["file"] = self.file.to_json()
        return block

    def to_json(self) -> dict[str, Any]:
        kept = self.to_block()
        if isinstance(self.artifact, dict):
            kept["artifact"] = self.artifact
        return kept

    @classmethod
    def from_json(cls, data: Mapping[str, Any]) -> CallResult:
        file = data.get("file")
        return cls(
            call_id=str(data.get("tool_use_id") or ""),
            name=str(data.get("atlas_name") or ""),
            content=data.get("content") or "",
            outcome=Outcome(data.get("outcome") or Outcome.DONE),
            artifact=data.get("artifact"),
            denied_reason=data.get("denied_reason"),
            file=FileVersion(file["path"], file["version"]) if file else None,
        )


@dataclass(frozen=True)
class CallRecord:
    call: ToolCall
    status: CallStatus = CallStatus.OPEN
    changes: bool = False
    mark: Mapping[str, Any] | None = None
    result: CallResult | None = None

    @property
    def settled(self) -> bool:
        return self.result is not None


def calls_in(content: Blocks) -> tuple[ToolCall, ...]:
    found = [block for block in content if block.get("type") == "tool_use"]
    return tuple(
        ToolCall(
            id=str(block.get("id") or ""),
            name=str(block.get("name") or ""),
            args=dict(block.get("input") or {}),
            broken=str(block.get("broken") or ""),
            position=position,
        )
        for position, block in enumerate(found)
    )


def results_entry(results: Iterable[CallResult], *, run_id: str = "") -> Entry:
    return Entry(EntryKind.RESULTS, [result.to_block() for result in results], run_id=run_id)


def new_call_id() -> str:
    return f"call_{uuid4().hex[:24]}"


def with_own_ids(content: Blocks, known: Collection[str]) -> Blocks:
    taken = set(known)
    out: Blocks = []
    for block in content:
        if block.get("type") == "tool_use":
            call_id = str(block.get("id") or "")
            if not call_id or len(call_id) > _ID_CHARS or call_id in taken:
                block = {**block, "id": new_call_id()}
            taken.add(str(block["id"]))
        out.append(block)
    return out
