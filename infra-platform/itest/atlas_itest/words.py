from __future__ import annotations

import json
import os
import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SOURCE = "zh-CN"
SKIPPED = frozenset({"node_modules", "public", "out", "dist", "android", "bench"})
CHINESE = re.compile(r"[一-鿿]")
MANY = 40
_SLOT = re.compile(r"\{(\w+)\}")
_TAG = re.compile(r"</?\w+>")
_FORMS = ("", "_one", "_other")


@dataclass(frozen=True)
class Phrase:
    ours: str
    theirs: tuple[str, ...]
    shape: re.Pattern[str] | None
    slots: tuple[str, ...]


def _files(root: Path) -> Iterator[Path]:
    for folder, below, names in os.walk(root):
        below[:] = sorted(d for d in below if d not in SKIPPED and not d.startswith("."))
        if Path(folder).name == "locales" and f"{SOURCE}.json" in names:
            yield Path(folder, f"{SOURCE}.json")


def _phrase(ours: str, theirs: tuple[str, ...]) -> Phrase:
    slots = tuple(_SLOT.findall(ours))
    if not slots:
        return Phrase(ours, theirs, None, ())
    fixed = [re.escape(part) for part in _SLOT.split(ours)[::2]]
    return Phrase(ours, theirs, re.compile("(.+?)".join(fixed) + r"\Z", re.DOTALL), slots)


def _anything(text: str) -> str:
    return ".+?".join(re.escape(part) for part in _SLOT.split(text)[::2])


class Words:
    def __init__(self, locale: str, root: Path = ROOT) -> None:
        self.locale = locale
        self._exact: dict[str, set[str]] = {}
        phrases: set[Phrase] = set()
        for file in _files(root):
            ours = json.loads(file.read_text(encoding="utf-8"))
            theirs = json.loads(file.with_name(f"{locale}.json").read_text(encoding="utf-8"))
            for key, text in ours.items():
                said = tuple(_TAG.sub("", theirs[k]) for f in _FORMS if (k := key + f) in theirs)
                if CHINESE.search(_SLOT.sub("", text)) and said:
                    phrases.add(_phrase(_TAG.sub("", text), said))
        for p in phrases:
            if p.shape is None:
                self._exact.setdefault(p.ours, set()).update(p.theirs)
        self._phrases = sorted(phrases, key=lambda p: (-len(_SLOT.sub("", p.ours)), p.ours))

    def said(self, text: str) -> tuple[str, ...]:
        if not CHINESE.search(text):
            return (text,)
        if found := self._exact.get(text):
            return tuple(sorted(found))
        for p in self._phrases:
            if p.shape and (match := p.shape.match(text)):
                found = zip(p.slots, match.groups(), strict=True)
                values = {name: self.said(value)[0] for name, value in found}
                return tuple(sorted({_filled(other, values) for other in p.theirs}))
        return (text,)

    def knows(self, text: str) -> bool:
        return self.said(text) != (text,)

    def looked_for(self, wanted: str, exact: bool = False) -> str | re.Pattern[str]:
        if not CHINESE.search(wanted):
            return wanted
        if self.knows(wanted):
            return _any_of((re.escape(x) for x in self.said(wanted)), exact, exact)
        parts = [] if exact else [p for p in self._phrases if wanted in p.ours]
        return self._matching(parts) or wanted

    def matched_by(self, wanted: re.Pattern[str]) -> re.Pattern[str]:
        if not CHINESE.search(wanted.pattern):
            return wanted
        found = [p for p in self._phrases if wanted.search(p.ours)]
        starts, ends = wanted.pattern.startswith("^"), wanted.pattern.endswith("$")
        return self._matching(found, starts, ends, wanted) or wanted

    def _matching(
        self,
        found: list[Phrase],
        starts: bool = False,
        ends: bool = False,
        also: re.Pattern[str] | None = None,
    ) -> re.Pattern[str] | None:
        if not found or (also is None and len(found) > MANY):
            return None
        said = sorted({_anything(text) for p in found for text in p.theirs})
        return _any_of([*said, *([also.pattern] if also else [])], starts, ends)

    def left(self, page: str) -> list[str]:
        lines = {line.strip() for line in page.splitlines()}
        return sorted(x for x in lines if CHINESE.search(x) and self.knows(x))


def _filled(text: str, values: dict[str, str]) -> str:
    return _SLOT.sub(lambda slot: values.get(slot[1], slot[0]), text)


def _any_of(said: Iterable[str], starts: bool, ends: bool) -> re.Pattern[str]:
    whole = f"(?:{'|'.join(said)})"
    return re.compile((r"^\s*" if starts else "") + whole + (r"\s*$" if ends else ""), re.I)
