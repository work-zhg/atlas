from __future__ import annotations

from collections.abc import Sequence
from pathlib import PurePosixPath

from .report import named
from .saving import Saving
from .stop import Stop
from .workcopy import WorkCopy

__all__ = ["Opening"]


class Opening:
    def __init__(self, work: WorkCopy, *, files: Sequence[str] = (), discard: bool = False) -> None:
        self._work = work
        self._files = files
        self._discard = discard

    def run(self) -> str:
        work = self._work
        tip = work.fetch()
        Saving.settle(work, tip)
        snapshot = work.snapshot()
        unsaved = work.trees.diff(work.head, snapshot)
        if unsaved and not self._discard:
            head = [f"目录：{work.at}", "", "这里有还没保存的改动，所以没有换成最新的内容："]
            head += [f"- {named(c)}" for c in unsaved[:20]]
            head.append("要接着改，改完直接保存；不要这些改动，加上 --discard 再运行。")
            return "\n".join([*head, *self._fetched()])
        work.move(tip, snapshot, tip)
        work.save_state(attempts=0)
        return "\n".join([*self._opened(), *self._fetched()])

    def _opened(self) -> list[str]:
        work = self._work
        about = work.git.text("log", "-1", "--format=%h %an %ad %s", "--date=format:%m-%d %H:%M")
        files = work.trees.files(work.head)
        lines = [f"目录：{work.at}", f"最新一次提交：{about}", f"共 {len(files)} 个文件。"]
        missing = [p for p in work.large(files) if self._pointer(p) and p not in self._files]
        if missing:
            lines.append(
                f"其中 {len(missing)} 个大文件（图片、PDF、Office 等）还没有下载，"
                "现在打开只能看到几行说明文字；用到哪个，加上 --file <路径> 再运行一次。"
            )
        return lines

    def _pointer(self, path: str) -> bool:
        at = self._work.at / path
        if at.is_symlink() or not at.is_file():
            return False
        with at.open("rb") as opened:
            return self._work.trees.is_pointer(opened.read(64))

    def _fetched(self) -> list[str]:
        work = self._work
        lines = []
        there = work.trees.files(work.head)
        for path in self._files:
            at = work.at / path
            if path in there or at.is_file() or at.is_dir():
                continue
            name = PurePosixPath(path).name
            same = [p for p in there if PurePosixPath(p).name == name]
            found = f"名称相同的有：{'、'.join(same[:10])}" if same else "也没有名称相同的文件"
            lines.append(f"没有「{path}」，可能已经改名或删除；{found}。")
        lines += [f"已下载：{p}" for p in work.download(self._files)]
        if lines and not there:
            raise Stop("\n".join(lines))
        return lines
