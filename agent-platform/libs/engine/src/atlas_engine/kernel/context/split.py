from __future__ import annotations

from collections.abc import Sequence

from atlas_engine.contracts.calls import calls_in
from atlas_engine.contracts.ledger import Entry, EntryKind

__all__ = ["cut_points", "safe_cuts"]

_KEEP_ROUNDS = 3


def safe_cuts(entries: Sequence[Entry]) -> set[int]:
    safe = {0}
    waiting: set[str] = set()
    for index, entry in enumerate(entries):
        if entry.kind is EntryKind.RESULTS:
            waiting -= {str(block.get("tool_use_id")) for block in entry.content}
        elif entry.kind is EntryKind.REPLY:
            waiting |= {call.id for call in calls_in(entry.content)}
        if not waiting:
            safe.add(index + 1)
    return safe


def cut_points(entries: Sequence[Entry], *, keep_turns: int) -> list[int]:
    safe = safe_cuts(entries)
    turns = [
        index
        for index, entry in enumerate(entries)
        if entry.kind is EntryKind.USER
        and (index == 0 or entries[index - 1].kind is not EntryKind.USER)
    ]
    rounds = [
        index
        for index, entry in enumerate(entries)
        if entry.kind is EntryKind.REPLY and calls_in(entry.content)
    ]
    wanted = [
        *(turns[-keep] for keep in range(keep_turns, 0, -1) if len(turns) >= keep),
        *(rounds[-keep] for keep in range(_KEEP_ROUNDS, 0, -1) if len(rounds) >= keep),
    ]
    cuts = (next(at for at in range(point, -1, -1) if at in safe) for point in wanted)
    return list(dict.fromkeys(cut for cut in cuts if cut > 0))
