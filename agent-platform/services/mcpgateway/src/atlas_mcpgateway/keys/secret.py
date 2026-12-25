from __future__ import annotations

import hashlib
import secrets
from dataclasses import dataclass, field

__all__ = ["KeySecret"]

_PREFIX = "mk-"


@dataclass(frozen=True)
class KeySecret:
    text: str = field(repr=False)

    @classmethod
    def generate(cls) -> KeySecret:
        return cls(_PREFIX + secrets.token_urlsafe(32))

    @property
    def digest(self) -> str:
        return hashlib.sha256(self.text.encode()).hexdigest()

    @property
    def tail(self) -> str:
        return self.text[-4:]

    @staticmethod
    def mask(tail: str) -> str:
        return f"{_PREFIX}…{tail}"
