from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Any, Protocol

from .calls import CallRecord, CallResult, CallStatus
from .ledger import Entry, Opening

__all__ = [
    "Change",
    "Committed",
    "Journal",
    "JournalBroken",
    "MemoryJournal",
    "Started",
    "merged",
]


class JournalBroken(Exception):
    pass


@dataclass(frozen=True)
class Started:
    call_id: str
    mark: Mapping[str, Any] | None = None


@dataclass(frozen=True)
class Change:
    entries: tuple[Entry, ...] = ()
    opened: tuple[CallRecord, ...] = ()
    started: tuple[Started, ...] = ()
    finished: tuple[CallResult, ...] = ()
    settled: tuple[str, ...] = ()
    state: Mapping[str, Any] = field(default_factory=dict)
    opening: Opening | None = None
    compacted: bool = False
    take_inputs: bool = False


def merged(changes: Sequence[Change]) -> Change:
    if len(changes) == 1:
        return changes[0]
    openings = [change.opening for change in changes if change.opening is not None]
    state: dict[str, Any] = {}
    for change in changes:
        state.update(change.state)
    return Change(
        entries=tuple(entry for change in changes for entry in change.entries),
        opened=tuple(record for change in changes for record in change.opened),
        started=tuple(started for change in changes for started in change.started),
        finished=tuple(result for change in changes for result in change.finished),
        settled=tuple(call_id for change in changes for call_id in change.settled),
        state=state,
        opening=openings[-1] if openings else None,
        compacted=any(change.compacted for change in changes),
        take_inputs=any(change.take_inputs for change in changes),
    )


@dataclass(frozen=True)
class Committed:
    seqs: tuple[int, ...] = ()
    inputs: tuple[Entry, ...] = ()
    taken: tuple[Mapping[str, Any], ...] = ()


class Journal(Protocol):
    async def commit(self, change: Change) -> Committed: ...


class MemoryJournal:
    def __init__(self, entries: Sequence[Entry] = ()) -> None:
        self.entries: list[Entry] = []
        self.calls: dict[str, CallRecord] = {}
        self.state: dict[str, Any] = {}
        self.opening: Opening | None = None
        self.changes: list[Change] = []
        self.waiting: list[Entry] = []
        self._append(entries)

    async def commit(self, change: Change) -> Committed:
        self.changes.append(change)
        seqs = self._append(change.entries)
        for record in change.opened:
            self.calls[record.call.id] = record
        for started in change.started:
            self.calls[started.call_id] = replace(
                self.calls[started.call_id], status=CallStatus.STARTED, mark=started.mark
            )
        for result in change.finished:
            self.calls[result.call_id] = replace(
                self.calls[result.call_id], status=CallStatus.DONE, result=result
            )
        for call_id in change.settled:
            self.calls.pop(call_id, None)
        self.state.update(change.state)
        self.opening = change.opening or self.opening
        if not change.take_inputs or not self.waiting:
            return Committed(seqs)
        taken, self.waiting = self.waiting, []
        self._append(taken)
        inputs = tuple(self.entries[-len(taken) :])
        return Committed(seqs, inputs, tuple({"content": entry.content} for entry in inputs))

    def _append(self, entries: Sequence[Entry]) -> tuple[int, ...]:
        first = len(self.entries) + 1
        self.entries.extend(entry.at(seq) for seq, entry in enumerate(entries, first))
        return tuple(range(first, first + len(entries)))
