from __future__ import annotations

import re
from dataclasses import dataclass

__all__ = ["CommitMessage"]

_TRAILER = re.compile(r"^(Edited-By|Source|Conversation|Reverts): (.+)$")
_TITLE = 200
_DEFAULT = "zh-CN"
_WORDS = {
    "zh-CN": ("撤销：", "恢复：", "修改文件"),
    "en-US": ("Undo: ", "Redo: ", "Edit files"),
}


def _line(text: str) -> str:
    return " ".join(text.split())


def _words(locale: str) -> tuple[str, str, str]:
    return _WORDS.get(locale, _WORDS[_DEFAULT])


def _after(which: int, title: str) -> str | None:
    said = next((w[which] for w in _WORDS.values() if title.startswith(w[which])), None)
    return None if said is None else title.removeprefix(said)


@dataclass(frozen=True)
class CommitMessage:
    title: str
    edited_by: str | None = None
    source: str | None = None
    reverts: str | None = None
    conversation: str | None = None

    def render(self, locale: str = _DEFAULT) -> str:
        named = (
            ("Edited-By", self.edited_by),
            ("Source", self.source),
            ("Conversation", self.conversation),
            ("Reverts", self.reverts),
        )
        trailers = [f"{name}: {_line(value)}" for name, value in named if value and _line(value)]
        title = _line(self.title)[:_TITLE] or _words(locale)[2]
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
        locale: str = _DEFAULT,
    ) -> CommitMessage:
        undo, redo, _ = _words(locale)
        undone = _after(0, self.title)
        if undone is not None:
            title = redo + undone
        else:
            again = _after(1, self.title)
            title = undo + (self.title if again is None else again)
        return CommitMessage(title, edited_by, source, commit_id, conversation)
