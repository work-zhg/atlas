from __future__ import annotations

import re
from typing import Any

from atlas_engine.runtime import OTHER_MAX_CHARS

__all__ = ["parse_answer", "question_text"]


def question_text(question: dict[str, Any], number: int, total: int) -> str:
    head = f"（{number}/{total}）" if total > 1 else ""
    lines = [f"{head}{question['question']}", ""]
    for n, option in enumerate(question["options"], 1):
        mark = "（推荐）" if option.get("recommended") else ""
        about = f"：{option['description']}" if option.get("description") else ""
        lines.append(f"{n}. {option['label']}{mark}{about}")
    many = "可以选几个，如 1 3；" if question.get("multi_select") else ""
    lines += ["", f"回复编号选择，{many}都不合适就直接写你的想法。"]
    return "\n".join(lines)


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
