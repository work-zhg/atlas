from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import replace
from typing import Any

from atlas_engine.contracts.calls import CallRecord, CallResult, CallStatus, results_entry
from atlas_engine.contracts.journal import Change, Committed, Journal, JournalBroken
from atlas_engine.contracts.ledger import Entry, EntryKind, Opening
from atlas_engine.contracts.model import ModelTraits
from atlas_engine.contracts.suspension import WaitingOn
from atlas_engine.kernel.emit import delivered
from atlas_engine.kernel.ledger import LedgerView, without_data, without_image_data

__all__ = ["Turn", "notice"]


def notice(*blocks: dict[str, Any], run_id: str = "") -> Entry:
    return Entry(EntryKind.NOTICE, list(blocks), run_id=run_id)


class Turn:
    def __init__(
        self,
        *,
        run_id: str,
        journal: Journal,
        opening: Opening,
        traits: ModelTraits,
        entries: Sequence[Entry] = (),
        calls: Sequence[CallRecord] = (),
        waits: Mapping[str, Any] | None = None,
        decisions: Mapping[str, Any] | None = None,
        state: Mapping[str, Any] | None = None,
    ) -> None:
        self.run_id = run_id
        self.opening = opening
        self.traits = traits
        self.entries = list(entries)
        self.calls = {record.call.id: record for record in calls}
        self.waits: WaitingOn = dict(waits or {})
        self.decisions = dict(decisions or {})
        self.state = dict(state or {})
        self.taken: list[Entry] = []
        self._journal = journal

    @property
    def view(self) -> LedgerView:
        return LedgerView(self.entries, self.opening, vision=self.traits.vision)

    @property
    def batch(self) -> list[CallRecord]:
        return sorted(self.calls.values(), key=lambda record: record.call.position)

    @property
    def mine(self) -> list[Entry]:
        return [entry for entry in self.entries if entry.run_id == self.run_id]

    async def commit(self, change: Change) -> Committed:
        stored = replace(
            change,
            entries=tuple(without_image_data(entry) for entry in change.entries),
            finished=tuple(_light(result) for result in change.finished),
        )
        await delivered()
        try:
            committed = await self._journal.commit(stored)
        except JournalBroken:
            raise
        except Exception as exc:
            raise JournalBroken("写不进账本") from exc
        seqs = [*committed.seqs, *(0 for _ in change.entries[len(committed.seqs) :])]
        self.entries.extend(entry.at(seq) for entry, seq in zip(change.entries, seqs, strict=True))
        self.entries.extend(committed.inputs)
        self.taken.extend(committed.inputs)
        for record in change.opened:
            self.calls[record.call.id] = record
        for started in change.started:
            self.calls[started.call_id] = replace(
                self.calls[started.call_id], status=CallStatus.STARTED, mark=started.mark
            )
        for result in change.finished:
            self.waits.pop(result.call_id, None)
            self.calls[result.call_id] = replace(
                self.calls[result.call_id], status=CallStatus.DONE, result=result
            )
        for call_id in change.settled:
            self.calls.pop(call_id, None)
        self.state.update(change.state)
        if change.opening is not None:
            self.opening = change.opening
        return committed

    async def add(self, *entries: Entry, **about: Any) -> Committed:
        return await self.commit(Change(entries=entries, **about))

    async def settle(
        self, results: Sequence[CallResult], extra: Iterable[Entry] = (), **about: Any
    ) -> Committed:
        return await self.commit(
            Change(
                entries=(results_entry(results, run_id=self.run_id), *extra),
                settled=tuple(record.call.id for record in self.batch),
                **about,
            )
        )

    def seen_version(self, path: str) -> str | None:
        for record in reversed(self.batch):
            if record.result is not None and (file := record.result.file) and file.path == path:
                return file.version
        for entry in reversed(self.view.render()):
            for block in reversed(entry.content):
                file = block.get("file")
                if isinstance(file, dict) and file.get("path") == path:
                    return str(file.get("version") or "")
        return None


def _light(result: CallResult) -> CallResult:
    if not isinstance(result.content, list):
        return result
    return replace(result, content=without_data(result.content))
