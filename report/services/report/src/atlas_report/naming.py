from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import fields, is_dataclass
from typing import Any, overload

from atlas_base import LOCALES, Text

__all__ = ["PRESETS", "PresetNames"]


class PresetNames:
    def __init__(self) -> None:
        self._known: dict[str, Text] = {}

    def learn(self, spec: Any) -> None:
        self._known.update({str(name): name for name in _names(spec)})

    @overload
    def shown(self, stored: str, preset: str | None) -> str: ...
    @overload
    def shown(self, stored: str | None, preset: str | None) -> str | None: ...
    def shown(self, stored: str | None, preset: str | None) -> str | None:
        return self._known.get(stored, stored) if preset and stored else stored

    def shown_in(self, value: Any, preset: str | None) -> Any:
        if not preset:
            return value
        if isinstance(value, Mapping):
            return {k: self.shown_in(v, preset) for k, v in value.items()}
        if isinstance(value, list):
            return [self.shown_in(v, preset) for v in value]
        return self.shown(value, preset) if isinstance(value, str) else value

    def like(self, needle: str) -> list[str]:
        wanted = needle.casefold()
        return [
            stored
            for stored, name in self._known.items()
            if any(wanted in name.to(locale).casefold() for locale in LOCALES)
        ]


PRESETS = PresetNames()


def _names(spec: Any) -> Iterable[Text]:
    if isinstance(spec, Text):
        yield spec
    elif is_dataclass(spec):
        for f in fields(spec):
            yield from _names(getattr(spec, f.name))
    elif isinstance(spec, Mapping):
        yield from _names(list(spec.values()))
    elif isinstance(spec, list | tuple):
        for item in spec:
            yield from _names(item)
