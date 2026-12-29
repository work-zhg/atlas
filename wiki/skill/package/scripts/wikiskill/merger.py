from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

from atlas_gitdoc import merge

from .tree import Changed, Entry, Trees

__all__ = ["Clash", "MergeResult", "Merger"]


@dataclass(frozen=True)
class Clash:
    path: str
    why: str


@dataclass
class MergeResult:
    entries: dict[str, Entry | None] = field(default_factory=dict)
    merged: list[str] = field(default_factory=list)
    clashes: list[Clash] = field(default_factory=list)


class Merger:
    def __init__(self, trees: Trees) -> None:
        self._trees = trees

    def rebase(self, base: str, mine: Sequence[Changed], onto: str) -> MergeResult:
        found = MergeResult()
        theirs = {c.old_path: c for c in self._trees.diff(base, onto) if c.old_path is not None}
        now = self._trees.files(onto)
        for change in mine:
            if change.old_path is None:
                self._place(found, now, change.shown, change.new, None)
            else:
                self._follow(found, now, change, change.old_path, theirs.get(change.old_path))
        return found

    @staticmethod
    def _place(
        found: MergeResult,
        now: dict[str, Entry],
        path: str,
        entry: Entry | None,
        leaving: str | None,
    ) -> None:
        there = now.get(path)
        if path != leaving and there is not None and there != entry:
            found.clashes.append(Clash(path, "别人刚建了同名的文件"))
            return
        if leaving is not None and leaving != path:
            found.entries[leaving] = None
        if there != entry:
            found.entries[path] = entry

    def _follow(
        self,
        found: MergeResult,
        now: dict[str, Entry],
        mine: Changed,
        old: str,
        theirs: Changed | None,
    ) -> None:
        if theirs is None:
            if mine.path is None:
                found.entries[old] = None
            else:
                self._place(found, now, mine.path, mine.new, old)
            return
        at = theirs.path
        if at is None or theirs.new is None:
            if mine.path is not None:
                found.clashes.append(Clash(old, "别人刚删除了这个文件"))
            return
        if mine.path is None:
            if theirs.old is not None and theirs.new.blob == theirs.old.blob:
                found.entries[at] = None
            else:
                found.clashes.append(Clash(at, "这里要删除它，别人刚改了内容"))
            return
        if mine.renamed and theirs.renamed and mine.path != at:
            found.clashes.append(Clash(at, f"别人刚把它改名为「{at}」"))
            return
        entry = self._content(mine, theirs)
        if entry is None:
            found.clashes.append(Clash(at, "别人刚改了同一处内容"))
            return
        if entry.blob not in (theirs.new.blob, mine.new.blob if mine.new else ""):
            found.merged.append(at)
        self._place(found, now, mine.path if mine.renamed else at, entry, at)

    def _content(self, mine: Changed, theirs: Changed) -> Entry | None:
        base, ours, other = mine.old, mine.new, theirs.new
        if base is None or ours is None or other is None:
            return None
        if ours.blob in (base.blob, other.blob):
            return other
        if other.blob == base.blob:
            return ours
        read = self._trees.blobs([base.blob, ours.blob, other.blob])
        sides = [read.get(e.blob, b"\0") for e in (base, ours, other)]
        if any(map(self._trees.is_pointer, sides)):
            return None
        joined = merge(*sides)
        return Entry(ours.mode, self._trees.store(joined)) if joined is not None else None
