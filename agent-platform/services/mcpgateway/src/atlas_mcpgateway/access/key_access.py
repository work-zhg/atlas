from __future__ import annotations

import time
from collections.abc import Collection, Mapping
from dataclasses import dataclass, field
from typing import Protocol

__all__ = ["AccessCache", "KeyAccess"]


@dataclass(frozen=True)
class KeyAccess:
    servers: frozenset[str] = frozenset()
    tools: Mapping[str, frozenset[str]] = field(default_factory=dict)

    def allows(self, service: str, tool: str) -> bool:
        return service in self.servers or tool in self.tools.get(service, ())

    def tools_of(self, service: str) -> frozenset[str]:
        return self.tools.get(service, frozenset())

    def touches(self, service: str) -> bool:
        return service in self.servers or bool(self.tools.get(service))


class _Source(Protocol):
    async def key_access(self, subjects: Collection[str]) -> dict[str, KeyAccess]: ...


class AccessCache:
    def __init__(self, source: _Source, ttl_s: float) -> None:
        self._source = source
        self._ttl = ttl_s
        self._rows: dict[str, tuple[float, KeyAccess]] = {}

    async def get(self, subject: str) -> KeyAccess:
        row = self._rows.get(subject)
        if row is not None and row[0] >= time.monotonic():
            return row[1]
        found = (await self._source.key_access([subject])).get(subject, KeyAccess())
        if self._ttl > 0:
            if len(self._rows) > 50_000:
                self._rows.clear()
            self._rows[subject] = (time.monotonic() + self._ttl, found)
        return found

    def forget(self, subject: str | None = None) -> None:
        if subject is None:
            self._rows.clear()
        else:
            self._rows.pop(subject, None)
