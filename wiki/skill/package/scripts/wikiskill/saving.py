from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import PurePosixPath

from atlas_gitdoc import CommitMessage

from .links import LinkUpdater
from .merger import Merger
from .office import OFFICE, Broken, OfficeCheck
from .recalc import Recalc, Recalculated
from .report import BUSY, SaveResult
from .scope import ChangeScope
from .stop import Stop
from .tree import Changed
from .workcopy import Pending, Pushed, WorkCopy, conversation, locale

__all__ = ["TRIES", "UNSURE", "Asked", "Saving"]

TRIES = 3
MAX_BYTES = 100 * 1024 * 1024
LARGE_BYTES = 5 * 1024 * 1024
ATTRIBUTES = ".gitattributes"
UNSURE = "网络断了，不确定有没有保存成功。请原样再运行一次：已经保存上的不会重复提交。"


@dataclass(frozen=True)
class Asked:
    message: str
    only: Sequence[str] = ()
    source: str | None = None
    allow_loss: bool = False


class Saving:
    def __init__(self, work: WorkCopy, asked: Asked) -> None:
        self._work = work
        self._asked = asked
        self._merger = Merger(work.trees)
        self._links = LinkUpdater(work.trees)
        self._scope = ChangeScope.of(str(work.at), asked.only)
        self._tracked = False
        self._notes: list[str] = []

    def run(self) -> str:
        work = self._work
        tip = work.fetch()
        earlier = self.settle(work, tip)
        snapshot = work.snapshot()
        kept, left = self._split(snapshot)
        if not kept:
            if earlier is not None:
                return SaveResult(earlier, left).render(work, earlier, tip)
            return self._nothing(left)
        if self._prepare(kept):
            snapshot = work.snapshot()
            kept, left = self._split(snapshot)
        self._check(kept)
        return self._deliver(snapshot, kept, left, tip)

    @staticmethod
    def settle(work: WorkCopy, tip: str) -> str | None:
        pending = work.state.pending
        if pending is None:
            return None
        if not work.published(pending.commit, tip):
            work.save_state(pending=None)
            return None
        snapshot = work.snapshot()
        since = work.trees.diff(pending.snapshot, snapshot)
        later = Merger(work.trees).rebase(pending.snapshot, since, pending.work)
        work.move(pending.commit, snapshot, work.trees.build(pending.work, later.entries))
        work.save_state(pending=None, attempts=0)
        return pending.commit

    def _split(self, snapshot: str) -> tuple[list[Changed], list[Changed]]:
        trees = self._work.trees
        kept, left = self._scope.split(
            trees.diff(self._work.head, snapshot), trees.files(snapshot).keys()
        )
        rules = [c for c in left if self._tracked and c.path == ATTRIBUTES]
        return [*kept, *rules], [c for c in left if c not in rules]

    def _nothing(self, left: Sequence[Changed]) -> str:
        if left:
            shown = "、".join(c.shown for c in left[:20])
            return f"没有保存：引用范围内没有改动。范围外或临时的改动有：{shown}"
        return "没有保存：文件和仓库里最新的一样，没有要提交的改动。"

    def _prepare(self, kept: Sequence[Changed]) -> bool:
        work = self._work
        paths = [c.path for c in kept if c.path is not None and c.new != c.old]
        touched = False
        large = work.large(paths)
        for path in paths:
            at = work.at / path
            if at.is_symlink() or not at.is_file():
                continue
            size = at.stat().st_size
            if size > MAX_BYTES:
                raise Stop(f"没有保存：「{path}」有 {size >> 20} MB，单个文件不能超过 100 MB")
            if size > LARGE_BYTES and path not in large and work.has_lfs:
                work.git.run("lfs", "track", "--filename", path)
                large.add(path)
                self._tracked = touched = True
            if PurePosixPath(path).suffix.lower() == ".xlsx":
                self._opens(path, at.read_bytes())
                done = Recalc.run(at)
                touched |= done is Recalculated.FRESH
                if done is Recalculated.FAILED:
                    self._notes.append(
                        f"{path}：公式没能重新计算，页面上可能还是旧的结果，请告诉用户"
                    )
        if large and not work.has_lfs:
            shown = "、".join(sorted(large))
            raise Stop(f"没有保存：沙箱里没有安装 Git LFS，不能提交大文件：{shown}")
        return touched

    def _opens(self, path: str, data: bytes) -> None:
        try:
            OfficeCheck.count(path, data)
        except Broken as exc:
            raise Stop(
                f"没有保存：「{path}」打不开了（{exc}）。"
                "请运行 open.py --discard 换回最新的文件，重新改。"
            ) from exc

    def _check(self, kept: Sequence[Changed]) -> None:
        lost: list[str] = []
        for change in kept:
            path = change.path
            if path is None or change.new is None or change.new == change.old:
                continue
            if PurePosixPath(path).suffix.lower() not in OFFICE:
                continue
            after = self._work.content(change.new, path)
            self._opens(path, after)
            same = change.old is not None and _suffix(change.old_path) == _suffix(path)
            before = self._work.content(change.old, path) if same and change.old else None
            lost += [f"- {path}：{loss}" for loss in OfficeCheck.compare(path, before, after)]
        if lost and not self._asked.allow_loss:
            raise Stop(
                "\n".join(
                    [
                        "没有保存：和修改前相比，下面的内容变少了。",
                        *lost,
                        "不是用户要求删的：运行 open.py --discard 换回原来的文件，重新改。",
                        "确实是用户要求删的：加上 --allow-loss 再保存。",
                    ]
                )
            )

    def _deliver(
        self, snapshot: str, kept: Sequence[Changed], left: Sequence[Changed], tip: str
    ) -> str:
        work = self._work
        while True:
            mine = self._merger.rebase(work.head, kept, tip)
            rest = self._merger.rebase(work.head, left, tip)
            dropped = [f"{c.path}：范围外的改动没有保留，{c.why}" for c in rest.clashes]
            notes = [*self._notes, *dropped]
            if mine.clashes:
                base = work.head
                latest = work.trees.build(tip, {**rest.entries, **mine.entries})
                work.move(tip, snapshot, latest)
                work.download([c.path for c in mine.clashes])
                self._missed()
                return SaveResult(clashes=mine.clashes, left_out=left, notes=notes).render(
                    work, base, tip
                )
            tree = work.trees.build(tip, mine.entries)
            linked = self._links.after(tree, kept)
            tree = work.trees.build(tree, linked)
            if tree == work.trees.build(tip, {}):
                work.move(tip, snapshot, work.trees.build(tip, rest.entries))
                return "没有保存：同样的改动仓库里已经有了，不用再提交。"
            asked = self._asked
            message = CommitMessage(
                asked.message,
                work.state.agent or None,
                asked.source,
                conversation=conversation(),
            )
            commit = work.commit(tree, tip, message.render(locale()))
            after = work.trees.build(commit, rest.entries)
            work.save_state(pending=Pending(commit, snapshot, after))
            pushed = work.push(commit)
            if pushed is Pushed.UNKNOWN:
                raise Stop(UNSURE)
            if pushed is Pushed.DONE:
                work.move(commit, snapshot, after)
                work.save_state(pending=None, attempts=0)
                done = SaveResult(commit, left, mine.merged, list(linked), notes=notes)
                return done.render(work, tip, tip)
            work.save_state(pending=None)
            self._missed()
            tip = work.fetch()

    def _missed(self) -> None:
        tries = self._work.state.attempts + 1
        self._work.save_state(attempts=0 if tries >= TRIES else tries)
        if tries >= TRIES:
            raise Stop(BUSY)


def _suffix(path: str | None) -> str:
    return PurePosixPath(path or "").suffix.lower()
