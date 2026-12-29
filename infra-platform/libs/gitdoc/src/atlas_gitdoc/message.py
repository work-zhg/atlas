from __future__ import annotations

import re
from dataclasses import dataclass

__all__ = ["CommitMessage"]

_TRAILER = re.compile(r"^(Edited-By|Source|Conversation|Reverts): (.+)$")
_TITLE = 200
_UNDO, _REDO = "撤销：", "恢复："


def _line(text: str) -> str:
    return " ".join(text.split())


@dataclass(frozen=True)
class CommitMessage:
    title: str
    edited_by: str | None = None
    source: str | None = None
    reverts: str | None = None
    conversation: str | None = None

    def render(self) -> str:
        named = (
            ("Edited-By", self.edited_by),
            ("Source", self.source),
            ("Conversation", self.conversation),
            ("Reverts", self.reverts),
        )
        trailers = [f"{name}: {_line(value)}" for name, value in named if value and _line(value)]
        title = _line(self.title)[:_TITLE] or "修改文件"
        return "\n".join([title, "", *trailers] if trailers else [title]) + "\n"

    @classmethod
    def parse(cls, text: str) -> CommitMessage:
        lines = text.strip().splitlines()
        found: dict[str, str] = {}
        for line in reversed(lines[1:]):
            m = _TRAILER.match(line.strip())
            if m is not None:
                found.setdefault(m[1], m[2].strip())
            elif line.strip() and ": " not in line:
                break
        return cls(
            lines[0].strip() if lines else "",
            found.get("Edited-By"),
            found.get("Source"),
            found.get("Reverts"),
            found.get("Conversation"),
        )

    def undoing(
        self,
        commit_id: str,
        *,
        edited_by: str | None = None,
        source: str | None = None,
        conversation: str | None = None,
    ) -> CommitMessage:
        if self.title.startswith(_UNDO):
            title = f"{_REDO}{self.title.removeprefix(_UNDO)}"
        else:
            title = f"{_UNDO}{self.title.removeprefix(_REDO)}"
        return CommitMessage(title, edited_by, source, commit_id, conversation)
