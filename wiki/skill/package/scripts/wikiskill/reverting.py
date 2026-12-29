from __future__ import annotations

from collections.abc import Sequence

from atlas_gitdoc import CommitMessage, FileChange, RevertPlanner, touched_by

from .report import BUSY, SaveResult, link_of
from .saving import TRIES, UNSURE, Saving
from .stop import Stop
from .tree import Changed, Entry
from .workcopy import Pending, Pushed, WorkCopy, conversation, locale

__all__ = ["Reverting"]

_MARK = b"\x00blob:"
_MOST = 5 * 1024 * 1024
_DEPTHS = (50, 1000, None)


class Reverting:
    def __init__(self, work: WorkCopy, commit: str, source: str | None = None) -> None:
        self._work = work
        self._asked = commit
        self._source = source

    def run(self) -> str:
        work = self._work
        tip = work.fetch()
        earlier = Saving.settle(work, tip)
        snapshot = work.snapshot()
        if work.trees.diff(work.head, snapshot):
            raise Stop("没有撤销：这里有还没保存的改动，先保存，或者用 open.py --discard 丢掉。")
        if earlier is not None and self._undid(earlier):
            return SaveResult(earlier).render(work, earlier, tip)
        for _ in range(TRIES):
            work.move(tip, snapshot, tip)
            commit = self._find(tip)
            tree = self._plan(commit, tip)
            message = CommitMessage.parse(work.git.text("log", "-1", "--format=%B", commit))
            undoing = message.undoing(
                commit,
                edited_by=work.state.agent or None,
                source=self._source,
                conversation=conversation(),
                locale=locale(),
            )
            made = work.commit(tree, tip, undoing.render(locale()))
            work.save_state(pending=Pending(made, work.snapshot(), made))
            pushed = work.push(made)
            if pushed is Pushed.UNKNOWN:
                raise Stop(UNSURE)
            work.save_state(pending=None)
            if pushed is Pushed.DONE:
                work.move(made, tip, made)
                return SaveResult(made).render(work, tip, tip)
            snapshot, tip = tip, work.fetch()
        raise Stop(BUSY)

    def _undid(self, commit: str) -> bool:
        said = CommitMessage.parse(self._work.git.text("log", "-1", "--format=%B", commit))
        return said.reverts is not None and said.reverts.startswith(self._asked)

    def _find(self, tip: str) -> str:
        work = self._work
        for depth in _DEPTHS:
            work.fetch(depth=depth)
            found = work.git.call(
                "rev-parse", "-q", "--verify", "--end-of-options", f"{self._asked}^{{commit}}"
            )
            commit = found.stdout.decode().strip()
            if commit and work.git.ok("merge-base", "--is-ancestor", commit, tip):
                if work.git.ok("rev-parse", "-q", "--verify", f"{commit}^"):
                    return commit
                if not work.shallow:
                    raise Stop("没有撤销：这是项目的第一次提交，不能撤销。")
            elif not work.shallow:
                break
        raise Stop(f"没有撤销：这个项目的历史里没有「{self._asked}」这次提交。")

    def _plan(self, commit: str, tip: str) -> str:
        trees = self._work.trees
        done = trees.diff(f"{commit}^", commit)
        since = trees.diff(commit, tip)
        moved = {c.old_path: c.path for c in since if c.renamed and c.old_path and c.path}
        now = trees.files(tip)
        named = {p for c in done for p in c.paths}
        there = {p: now[p] for p in named | {moved.get(p, p) for p in named} if p in now}
        sides = [e for c in done for e in (c.old, c.new) if e is not None]
        read = self._read([*sides, *there.values()])
        changes = [
            FileChange(
                c.path,
                c.old_path,
                read[c.old.blob] if c.old else None,
                read[c.new.blob] if c.new else None,
            )
            for c in done
        ]
        plan = RevertPlanner.plan(changes, {p: read[e.blob] for p, e in there.items()}, moved)
        if plan.blocked:
            raise Stop(self._blocked(commit, tip, plan.blocked, done, changes))
        if not plan.edits:
            raise Stop("没有撤销：这次修改的内容已经恢复，不用再撤销。")
        modes = {e.blob: e.mode for e in sides}
        entries: dict[str, Entry | None] = {}
        for edit in plan.edits:
            at = there.get(edit.from_path or edit.path)
            if edit.from_path is not None:
                entries[edit.from_path] = None
            if edit.content is None:
                entries[edit.path] = at if edit.from_path is not None else None
            elif edit.content.startswith(_MARK):
                blob = edit.content[len(_MARK) :].decode()
                entries[edit.path] = Entry(modes[blob], blob)
            else:
                mode = at.mode if at is not None else "100644"
                entries[edit.path] = Entry(mode, trees.store(edit.content))
        return trees.build(tip, entries)

    def _read(self, entries: Sequence[Entry]) -> dict[str, bytes]:
        found = self._work.trees.blobs(e.blob for e in entries)
        return {
            blob: _MARK + blob.encode()
            if len(data) > _MOST or b"\0" in data or self._work.trees.is_pointer(data)
            else data
            for blob, data in found.items()
        }

    def _blocked(
        self,
        commit: str,
        tip: str,
        paths: Sequence[str],
        done: Sequence[Changed],
        changes: Sequence[FileChange],
    ) -> str:
        by_path = {c.shown: change for c, change in zip(done, changes, strict=True)}
        later: list[str] = []
        for path in paths:
            for one in self._touching(commit, tip, path, by_path.get(path)):
                if one not in later:
                    later.append(one)
        lines = ["没有撤销：之后已有涉及相同内容的修改，请先撤销后续修改。"]
        lines += [f"- {path}" for path in paths]
        if later:
            lines += ["", "挡住撤销的是这几次修改（新的在前）："]
        for one in later:
            about = self._work.git.text("log", "-1", "--format=%h %an %s", one)
            lines.append(f"- {about}（{link_of(self._work.state.project, one)}）")
        return "\n".join(lines)

    def _touching(
        self, commit: str, tip: str, path: str, change: FileChange | None
    ) -> Sequence[str]:
        git, trees = self._work.git, self._work.trees
        place = f":(literal){path}"
        after = git.text("log", "--format=%H", f"{commit}..{tip}", "--", place).split()
        if change is None or change.before is None or change.after is None:
            return after
        if change.after.startswith(_MARK):
            return after
        versions = [trees.files(one).get(path) for one in reversed(after)]
        if any(v is None for v in versions):
            return after
        read = self._read([v for v in versions if v is not None])
        texts = [read[v.blob] for v in versions if v is not None]
        hit = touched_by(change.before, change.after, texts)
        oldest_first = list(reversed(after))
        return [oldest_first[i] for i in reversed(hit)] or after
