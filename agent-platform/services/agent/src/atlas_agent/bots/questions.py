from __future__ import annotations

import re
from typing import Any

from atlas_base import localize
from atlas_engine.runtime import OTHER_MAX_CHARS

from ..i18n import t

__all__ = ["parse_answer", "question_text"]


def question_text(question: dict[str, Any], number: int, total: int) -> str:
    asked = question["question"]
    if total > 1:
        asked = t("bot.numbered", number=number, total=total, question=asked)
    lines = [asked, ""]
    for n, option in enumerate(question["options"], 1):
        label = option["label"]
        if option.get("recommended"):
            label = t("bot.recommended", label=label)
        if about := option.get("description"):
            label = t("bot.option", label=label, about=about)
        lines.append(f"{n}. {localize(label)}")
    how = t("bot.replyMany") if question.get("multi_select") else t("bot.replyOne")
    return "\n".join(localize(line) for line in [*lines, "", how])


def parse_answer(question: dict[str, Any], text: str) -> dict[str, Any]:
    labels = [str(o["label"]) for o in question["options"]]
    text = text.strip()
    if text in labels:
        return {"selected": [text], "other": None}
    picked: list[str] = []
    for word in re.split(r"[\s,，、;；]+", text.rstrip("。.")):
        if word in labels:
            label = word
        elif word.isascii() and word.isdigit() and 1 <= int(word) <= len(labels):
            label = labels[int(word) - 1]
        else:
            picked = []
            break
        if label not in picked:
            picked.append(label)
    if len(picked) == 1 or (picked and question.get("multi_select")):
        return {"selected": picked, "other": None}
    return {"selected": [], "other": text[:OTHER_MAX_CHARS]}
