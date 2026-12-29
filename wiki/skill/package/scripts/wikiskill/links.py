from __future__ import annotations

from collections.abc import Sequence
from pathlib import PurePosixPath
from urllib.parse import quote

from atlas_gitdoc import LinkRewriter, merge

from .tree import Changed, Entry, Trees

__all__ = ["LinkUpdater"]

_MARKDOWN = {".md", ".markdown", ".mdx"}
_MOST = 5 * 1024 * 1024


class LinkUpdater:
    def __init__(self, trees: Trees) -> None:
        self._trees = trees

    def after(self, tree: str, changes: Sequence[Changed]) -> dict[str, Entry | None]:
        moved = [(c, c.old_path, c.path) for c in changes if c.renamed and c.old_path and c.path]
        gone = [c.old_path for c in changes if c.path is None and c.old_path is not None]
        if not moved and not gone:
            return {}
        entries = {p: e for p, e in self._trees.files(tree).items() if _markdown(p)}
        before = self._texts([c.old for c, *_ in moved if c.old is not None])
        read = self._texts(list(entries.values()))
        texts = {p: read[e.blob] for p, e in entries.items() if e.blob in read}
        was = dict(texts)
        for change, old, new in moved:
            text = before.get(change.old.blob) if change.old is not None else None
            if new in texts and text is not None:
                fixed = LinkRewriter.moved({old: text}, old, new).get(old, text)
                joined = merge(text.encode(), texts[new].encode(), fixed.encode())
                texts[new] = joined.decode() if joined is not None else texts[new]
        for _, old, new in moved:
            texts |= LinkRewriter.moved(_mentioning(texts, old), old, new)
        for path in gone:
            texts |= LinkRewriter.removed(_mentioning(texts, path), path)
        return {
            p: Entry(entries[p].mode, self._trees.store(text.encode()))
            for p, text in texts.items()
            if text != was[p]
        }

    def _texts(self, entries: Sequence[Entry]) -> dict[str, str]:
        out: dict[str, str] = {}
        wanted = [e.blob for e in entries if e.mode.startswith("100")]
        for blob, data in self._trees.blobs(wanted).items():
            if len(data) <= _MOST and not self._trees.is_pointer(data):
                try:
                    out[blob] = data.decode()
                except UnicodeDecodeError:
                    continue
        return out


def _markdown(path: str) -> bool:
    return PurePosixPath(path).suffix.lower() in _MARKDOWN


def _mentioning(texts: dict[str, str], path: str) -> dict[str, str]:
    name = PurePosixPath(path).name
    ways = {name, quote(name), quote(name, safe="".join(c for c in name if ord(c) > 127))}
    return {p: t for p, t in texts.items() if p != path and any(way in t for way in ways)}
