from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from .items import Subject

__all__ = ["MANUAL", "Target"]

MANUAL = "SKILL.md"


@dataclass(frozen=True)
class Target:
    path: str
    subject: Subject

    @classmethod
    def description(cls, text: str) -> Target:
        return cls(MANUAL, Subject.of_text("description", text))

    @classmethod
    def package(cls, files: Sequence[Mapping[str, Any]]) -> list[Target]:
        each = [cls(f["path"], Subject(f["kind"], f["sha256"])) for f in files]
        scripts = sorted(f["sha256"] for f in files if f["kind"] == "script")
        if scripts:
            manual = next(f["sha256"] for f in files if f["path"] == MANUAL)
            each.append(cls(MANUAL, Subject.of_parts("consistency", [manual, *scripts])))
        return each
