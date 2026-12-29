from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import PurePosixPath

from .merger import Clash
from .tree import Changed
from .workcopy import WorkCopy

__all__ = ["BUSY", "SaveResult", "link_of", "named"]

BUSY = "没有保存：文件正在被频繁修改，已经连续 3 次被别人抢先。请告诉用户稍后重试，不要接着再试。"
_DIFF_LINES = 60


def link_of(project: str, commit: str) -> str:
    return f"/wiki-ui/projects/{project}?commit={commit}"


def named(change: Changed) -> str:
    if change.path is None:
        return f"删除 {change.old_path}"
    if change.old_path is None:
        return f"新建 {change.path}"
    if change.renamed:
        return f"{change.old_path} 改名为 {change.path}"
    return f"修改 {change.path}"


@dataclass
class SaveResult:
    commit: str | None = None
    left_out: Sequence[Changed] = ()
    merged: Sequence[str] = ()
    relinked: Sequence[str] = ()
    clashes: Sequence[Clash] = ()
    notes: list[str] = field(default_factory=list)

    def render(self, work: WorkCopy, base: str, tip: str) -> str:
        lines = self._clashed(work, base, tip) if self.clashes else self._saved(work)
        if self.left_out:
            lines += ["", "下面的改动不在这次引用的范围内，或者是临时文件，没有提交："]
            lines += [f"- {named(c)}" for c in self.left_out[:50]]
            if len(self.left_out) > 50:
                lines.append(f"- 另外 {len(self.left_out) - 50} 个")
        lines += [f"- {note}" for note in self.notes]
        return "\n".join(lines)

    def _saved(self, work: WorkCopy) -> list[str]:
        assert self.commit is not None
        lines = ["已保存。", ""]
        counts = _counts(work, self.commit)
        for change in work.trees.diff(f"{self.commit}^", self.commit):
            path = change.shown
            if PurePosixPath(path).name.startswith("."):
                continue
            extra = "，更新了指向改名或删除文件的链接" if path in self.relinked else ""
            lines.append(f"- {named(change)}{counts.get(path, '')}{extra}")
        if self.merged:
            files = "、".join(self.merged)
            lines += ["", f"保存时别人也改了 {files} 的其他地方，两边的改动都保留了。"]
        lines += ["", f"查看改动：{link_of(work.state.project, self.commit)}"]
        lines.append(f"提交号：{self.commit}")
        return lines

    def _clashed(self, work: WorkCopy, base: str, tip: str) -> list[str]:
        lines = ["没有保存：打开以后别人也改了同样的内容。下面的文件已经换成最新的，"]
        lines[0] += "请按用户原来的要求在最新内容上重新改，再保存一次。没列出的改动还在，不用重做。"
        for clash in self.clashes:
            lines += ["", f"- {clash.path}：{clash.why}"]
            shown = _diff(work, base, tip, clash.path)
            if shown:
                lines += ["  别人改了：", *(f"  {line}" for line in shown)]
        return lines


def _counts(work: WorkCopy, commit: str) -> dict[str, str]:
    raw = work.git.run("diff", "--numstat", "-z", "-M", f"{commit}^", commit)
    parts = iter(raw.decode(errors="surrogateescape").split("\0"))
    found: dict[str, str] = {}
    for head in parts:
        if not head.strip():
            continue
        added, removed, path = head.split("\t")
        if not path:
            next(parts)
            path = next(parts)
        if added != "-" and (added, removed) != ("0", "0"):
            found[path] = f"（增加 {added} 行，减少 {removed} 行）"
    large = work.large(found)
    return {p: text for p, text in found.items() if p not in large}


def _diff(work: WorkCopy, base: str, tip: str, path: str) -> list[str]:
    if work.large([path]):
        return []
    raw = work.git.run("diff", "-M", "-U1", base, tip, "--", f":(literal){path}")
    lines = raw.decode(errors="replace").splitlines()
    start = next((i for i, line in enumerate(lines) if line.startswith("@@")), len(lines))
    shown = lines[start : start + _DIFF_LINES]
    return [*shown, "…"] if len(lines) > start + _DIFF_LINES else shown
