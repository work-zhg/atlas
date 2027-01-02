from __future__ import annotations

import json
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from atlas_engine.contracts.calls import Outcome, calls_in
from atlas_engine.contracts.ledger import Entry, EntryKind
from atlas_engine.contracts.tool_names import ASK_USER_QUESTION
from atlas_engine.kernel.context.blocks import SUMMARY
from atlas_engine.kernel.measure import result_text
from atlas_engine.kernel.tokens import estimate_text

__all__ = ["OUTCOMES", "render_conversation", "skeleton_summary"]

OUTCOMES = {
    Outcome.DONE: "成功",
    Outcome.FAILED: "失败",
    Outcome.NOT_RUN: "没有执行",
    Outcome.UNKNOWN: "不知道做没做成",
}

_USER_CHARS = 2_000
_ARGS_CHARS = 300
_SUMMARY_CHARS = 12_000
_HEAD = "（摘要没有写成，下面是程序列出的用户原话和用过的工具，没有经过概括）"
_DROPPED = "（更早的 {n} 条放不下，没有列出）"


def render_conversation(
    entries: Sequence[Entry],
    *,
    text_chars: int | None = None,
    args_chars: int | None = None,
    result_chars: int | None = None,
) -> list[str]:
    def results(entry: Entry) -> list[str]:
        return [
            f"[{_who(block)}] {block.get('atlas_name')}（{_outcome(block)}）："
            f"{_ends(result_text(block), result_chars)}"
            for block in entry.content
        ]

    return _rendered(entries, results, text_chars=text_chars, args_chars=args_chars)


def skeleton_summary(entries: Sequence[Entry], *, limit: int) -> str:
    def results(entry: Entry) -> list[str]:
        return [
            f"[工具] {block.get('atlas_name')}：{_outcome(block)}"
            if block.get("atlas_name") != ASK_USER_QUESTION
            else f"[用户（回答提问）] {_ends(result_text(block), _USER_CHARS)}"
            for block in entry.content
        ]

    lines = _rendered(entries, results, text_chars=_USER_CHARS, args_chars=_ARGS_CHARS, said=False)
    kept: list[str] = []
    room = limit - estimate_text(_HEAD)
    for line in reversed(lines):
        room -= estimate_text(line) + 1
        if room < 0:
            break
        kept.append(line)
    dropped = len(lines) - len(kept)
    return "\n".join([_HEAD, *([_DROPPED.format(n=dropped)] if dropped else []), *reversed(kept)])


def _rendered(
    entries: Sequence[Entry],
    results: Callable[[Entry], list[str]],
    *,
    text_chars: int | None,
    args_chars: int | None,
    said: bool = True,
) -> list[str]:
    lines: list[str] = []
    for entry in entries:
        match entry.kind:
            case EntryKind.USER:
                lines.append(f"[用户] {_ends(entry.text, text_chars)}")
            case EntryKind.REPLY:
                if said and (text := entry.text.strip()):
                    lines.append(f"[助手] {_ends(text, text_chars)}")
                lines.extend(
                    f"[助手用工具] {call.name} {_args(call.args, args_chars)}"
                    for call in calls_in(entry.content)
                )
            case EntryKind.RESULTS:
                lines.extend(results(entry))
            case EntryKind.NOTICE:
                lines.extend(
                    f"[更早的摘要] {_ends(str(block['text']), _SUMMARY_CHARS)}"
                    for block in entry.content
                    if block.get("name") == SUMMARY and block.get("text")
                )
    return lines


def _who(block: Mapping[str, Any]) -> str:
    return "用户（回答提问）" if block.get("atlas_name") == ASK_USER_QUESTION else "工具返回"


def _outcome(block: Mapping[str, Any]) -> str:
    return OUTCOMES[Outcome(block.get("outcome") or Outcome.DONE)]


def _args(args: Mapping[str, Any], limit: int | None) -> str:
    return _ends(json.dumps(args, ensure_ascii=False, default=str), limit)


def _ends(text: str, limit: int | None) -> str:
    if limit is None or len(text) <= limit:
        return text
    head, tail = int(limit * 0.7), int(limit * 0.3)
    return f"{text[:head]}…（中间省略 {len(text) - head - tail} 字）…{text[-tail:]}"
