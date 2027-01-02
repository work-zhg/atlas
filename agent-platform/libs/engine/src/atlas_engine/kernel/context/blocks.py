from __future__ import annotations

from typing import Any

from atlas_engine.contracts.ledger import Entry, EntryKind

__all__ = ["SUMMARY", "is_summary", "note"]

SUMMARY = "summary"


def note(name: str, text: str, **about: Any) -> dict[str, Any]:
    return {"type": "note", "name": name, "text": text, **about}


def is_summary(entry: Entry) -> bool:
    return entry.kind is EntryKind.NOTICE and any(
        block.get("name") == SUMMARY for block in entry.content
    )
