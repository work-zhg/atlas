from __future__ import annotations

import time
from collections.abc import Collection, Mapping
from dataclasses import dataclass, field
from typing import Protocol

from ..db.models import ALL_TOOLS

__all__ = ["AccessCache", "KeyAccess"]


@dataclass(frozen=True)
class KeyAccess:
    servers: frozenset[str] = frozenset()
    tools: Mapping[str, frozenset[str]] = field(default_factory=dict)

    @classmethod
    def of(cls, held: Mapping[str, Collection[str]]) -> KeyAccess:
        whole = frozenset(name for name, tools in held.items() if ALL_TOOLS in tools)
        return cls(whole, {n: frozenset(tools) for n, tools in held.items() if n not in whole})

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

    async def get(self, subjects: Collection[str]) -> dict[str, KeyAccess]:
        now = time.monotonic()
        fresh = {s: row[1] for s in subjects if (row := self._rows.get(s)) and row[0] >= now}
        missing = [s for s in subjects if s not in fresh]
        if not missing:
            return fresh
        asked = await self._source.key_access(missing)
        found = {s: asked.get(s, KeyAccess()) for s in missing}
        if self._ttl > 0:
            if len(self._rows) > 50_000:
                self._rows.clear()
            until = time.monotonic() + self._ttl
            self._rows |= {s: (until, access) for s, access in found.items()}
        return fresh | found
