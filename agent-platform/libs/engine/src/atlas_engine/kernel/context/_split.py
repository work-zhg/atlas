from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field


@dataclass(frozen=True)
class MessageFacts:
    index: int
    starts_turn: bool = False
    is_thinking_only: bool = False
    issues: frozenset[str] = field(default_factory=frozenset)
    answers: frozenset[str] = field(default_factory=frozenset)


def safe_boundaries(facts: Sequence[MessageFacts]) -> list[int]:
    boundaries: list[int] = [0]
    outstanding: set[str] = set()

    for i, fact in enumerate(facts):
        outstanding -= set(fact.answers)
        outstanding |= set(fact.issues)
        if not outstanding:
            boundaries.append(i + 1)

    if boundaries[-1] != len(facts):
        pass
    return boundaries


def plan_split(facts: Sequence[MessageFacts], *, keep_recent_turns: int) -> int:
    if keep_recent_turns < 1:
        raise ValueError("keep_recent_turns 至少为 1")

    starts = [i for i, f in enumerate(facts) if f.starts_turn]
    if len(starts) <= keep_recent_turns:
        return 0

    candidate = starts[len(starts) - keep_recent_turns]

    safe = set(safe_boundaries(facts))
    while candidate > 0 and candidate not in safe:
        candidate -= 1
    return candidate


def plan_split_within_turn(facts: Sequence[MessageFacts], *, keep_recent_rounds: int) -> int:
    if keep_recent_rounds < 1:
        raise ValueError("keep_recent_rounds 至少为 1")
    rounds = [i for i, f in enumerate(facts) if f.issues]
    if len(rounds) <= keep_recent_rounds:
        return 0
    candidate = rounds[len(rounds) - keep_recent_rounds]
    safe = set(safe_boundaries(facts))
    while candidate > 0 and candidate not in safe:
        candidate -= 1
    return candidate


def would_split_tool_pair(facts: Sequence[MessageFacts], index: int) -> bool:
    outstanding: set[str] = set()
    for fact in facts[:index]:
        outstanding -= set(fact.answers)
        outstanding |= set(fact.issues)
    return bool(outstanding)


def drop_thinking(facts: Sequence[MessageFacts], upto: int) -> list[int]:
    return [f.index for f in facts[:upto] if f.is_thinking_only]
