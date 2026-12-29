from __future__ import annotations

import posixpath
import re
from collections.abc import Callable, Mapping
from urllib.parse import quote, unquote

__all__ = ["LinkRewriter"]

_FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
_LABEL = r"(?:[^\[\]\\]|\\.|\[(?:[^\[\]\\]|\\.)*\])*"
_TITLE = r"(?:\"(?:[^\"\\]|\\.)*\"|'(?:[^'\\]|\\.)*'|\((?:[^()\\]|\\.)*\))"
_TARGET = r"<[^<>\n]*>|[^\s()<>]*(?:\([^\s()]*\)[^\s()]*)*"
_TOKEN = re.compile(
    r"(?P<ticks>`+)(?!`)(?:.+?)(?<!`)(?P=ticks)(?!`)"
    rf"|(?P<bang>!?)\[(?P<label>{_LABEL})\](?:"
    rf"\((?P<lead>\s*)(?P<target>{_TARGET})(?P<tail>(?:\s+{_TITLE})?\s*)\)"
    r"|\[(?P<ref>[^\[\]]*)\]|(?!\())",
    re.DOTALL,
)
_DEFINITION = re.compile(
    rf"^(?P<lead> {{0,3}}\[(?P<name>[^\[\]]+)\]:[ \t]*)(?P<target><[^<>\n]*>|\S+)"
    rf"(?P<tail>[ \t]*(?:{_TITLE})?[ \t]*)(?P<end>\r?\n|$)"
)
_SCHEME = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*:")
_SPECIAL = re.compile(r"[\s()<>%#?]")

_Change = Callable[[str], "str | None"]


def _split(target: str) -> tuple[str, str]:
    at = min((i for i in (target.find("#"), target.find("?")) if i >= 0), default=len(target))
    return target[:at], target[at:]


def _resolve(folder: str, target: str) -> str | None:
    raw = target[1:-1] if target.startswith("<") else target
    path, _ = _split(raw)
    if not path or _SCHEME.match(path) or path.startswith("//"):
        return None
    path = unquote(path)
    joined = path.lstrip("/") if path.startswith("/") else posixpath.join(folder, path)
    clean = posixpath.normpath(joined)
    return None if clean.startswith("..") else clean


def _written(target: str, folder: str, path: str) -> str:
    bracketed = target.startswith("<")
    raw = target[1:-1] if bracketed else target
    old, rest = _split(raw)
    new = f"/{path}" if old.startswith("/") else posixpath.relpath(path, folder or ".")
    if old.startswith("./") and not new.startswith("."):
        new = f"./{new}"
    if re.search(r"%[0-9A-Fa-f]{2}", old):
        new = quote(new, safe="/")
    elif not bracketed:
        new = _SPECIAL.sub(lambda m: quote(m.group()), new)
    return f"<{new}{rest}>" if bracketed else f"{new}{rest}"


def _name(label: str) -> str:
    return " ".join(label.split()).casefold()


class _Markdown:
    def __init__(self, text: str) -> None:
        self.parts: list[tuple[bool, str]] = []
        fence = ""
        plain: list[str] = []
        code: list[str] = []
        for line in text.splitlines(keepends=True):
            found = _FENCE.match(line)
            if fence:
                code.append(line)
                if found and found[1].startswith(fence) and not line.strip().strip(fence[0]):
                    fence = ""
                    self._flush(code, protected=True)
            elif found:
                self._flush(plain, protected=False)
                fence = found[1]
                code.append(line)
            else:
                plain.append(line)
        self._flush(plain, protected=False)
        self._flush(code, protected=True)

    def _flush(self, lines: list[str], *, protected: bool) -> None:
        if lines:
            self.parts.append((protected, "".join(lines)))
            lines.clear()

    def rewrite(self, target: _Change) -> str:
        return "".join(p if protected else _relink(p, target) for protected, p in self.parts)

    def unlink(self, gone: Callable[[str], bool]) -> str:
        names = {
            _name(m["name"])
            for protected, part in self.parts
            if not protected
            for line in part.splitlines(keepends=True)
            if (m := _DEFINITION.match(line)) and gone(m["target"])
        }
        return "".join(p if protected else _unlink(p, gone, names) for protected, p in self.parts)


def _relink(text: str, change: _Change) -> str:
    def inline(m: re.Match[str]) -> str:
        if m["ticks"] is not None:
            return m[0]
        label = _TOKEN.sub(inline, m["label"])
        if m["target"] is None:
            return m[0].replace(m["label"], label, 1)
        target = change(m["target"]) or m["target"]
        return f"{m['bang']}[{label}]({m['lead']}{target}{m['tail']})"

    def line(raw: str) -> str:
        m = _DEFINITION.match(raw)
        new = change(m["target"]) if m else None
        return raw if m is None or new is None else f"{m['lead']}{new}{m['tail']}{m['end']}"

    return _TOKEN.sub(inline, "".join(map(line, text.splitlines(keepends=True))))


def _unlink(text: str, gone: Callable[[str], bool], names: set[str]) -> str:
    def inline(m: re.Match[str]) -> str:
        if m["ticks"] is not None:
            return m[0]
        label = _TOKEN.sub(inline, m["label"])
        if m["target"] is not None:
            if gone(m["target"]):
                return label
            return f"{m['bang']}[{label}]({m['lead']}{m['target']}{m['tail']})"
        if _name(m["ref"] or m["label"]) in names:
            return label
        return m[0].replace(m["label"], label, 1)

    kept = [
        line
        for line in text.splitlines(keepends=True)
        if not ((m := _DEFINITION.match(line)) and _name(m["name"]) in names)
    ]
    return _TOKEN.sub(inline, "".join(kept))


class LinkRewriter:
    @staticmethod
    def moved(files: Mapping[str, str], old: str, new: str) -> dict[str, str]:
        out: dict[str, str] = {}
        for path, text in files.items():
            before, now = posixpath.dirname(path), path
            if path == old:
                now = new
            after = posixpath.dirname(now)

            def change(target: str, before: str = before, after: str = after) -> str | None:
                at = _resolve(before, target)
                if at is None or (at != old and before == after):
                    return None
                return _written(target, after, new if at == old else at)

            changed = _Markdown(text).rewrite(change)
            if changed != text:
                out[path] = changed
        return out

    @staticmethod
    def removed(files: Mapping[str, str], path: str) -> dict[str, str]:
        out: dict[str, str] = {}
        for at, text in files.items():
            if at == path:
                continue
            folder = posixpath.dirname(at)

            def gone(target: str, folder: str = folder) -> bool:
                return _resolve(folder, target) == path

            changed = _Markdown(text).unlink(gone)
            if changed != text:
                out[at] = changed
        return out
