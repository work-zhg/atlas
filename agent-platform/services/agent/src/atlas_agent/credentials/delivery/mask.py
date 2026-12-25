from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

__all__ = ["REDACTED", "SecretMask"]

REDACTED = "[已隐去的凭据]"
_MIN_LINE = 16
_MIN_VALUE = 8


@dataclass(frozen=True)
class SecretMask:
    _needles: tuple[str, ...] = ()

    @classmethod
    def build(cls, *, lines: list[str], values: list[str]) -> SecretMask:
        found: set[str] = set()
        for text in lines:
            for line in text.splitlines():
                line = line.strip()
                if len(line) >= _MIN_LINE and not line.startswith("-----"):
                    found.add(line)
        for value in values:
            value = value.strip()
            if len(value) >= _MIN_VALUE:
                found.add(value)
                found.update(x.strip() for x in value.splitlines() if len(x.strip()) >= _MIN_LINE)
        return cls(tuple(sorted(found, key=len, reverse=True)))

    def empty(self) -> bool:
        return not self._needles

    def redact(self, text: str) -> str:
        if not self._needles or not text:
            return text
        for needle in self._needles:
            if needle in text:
                text = text.replace(needle, REDACTED)
        return text

    def redactor(self) -> Callable[[str], str] | None:
        return None if self.empty() else self.redact
