from __future__ import annotations

import json
from collections.abc import AsyncGenerator, AsyncIterator
from dataclasses import dataclass
from typing import Any

__all__ = ["KEEPALIVE", "SSEEvent", "iter_sse"]

KEEPALIVE = b": keepalive\n\n"


@dataclass
class SSEEvent:
    event: str | None
    data: str
    _parsed: Any = None

    def json(self) -> Any:
        if self._parsed is None:
            self._parsed = json.loads(self.data)
        return self._parsed

    @property
    def done(self) -> bool:
        return self.data.strip() == "[DONE]"

    def encode(self) -> bytes:
        head = f"event: {self.event}\n" if self.event else ""
        body = "\n".join(f"data: {line}" for line in self.data.split("\n"))
        return f"{head}{body}\n\n".encode()

    @classmethod
    def of(cls, data: Any, event: str | None = None) -> SSEEvent:
        text = (
            data
            if isinstance(data, str)
            else json.dumps(data, ensure_ascii=False, separators=(",", ":"))
        )
        return cls(event, text, None if isinstance(data, str) else data)


async def iter_sse(lines: AsyncIterator[str]) -> AsyncGenerator[SSEEvent]:
    event: str | None = None
    data: list[str] = []
    async for raw in lines:
        line = raw.rstrip("\r")
        if not line:
            if data:
                yield SSEEvent(event, "\n".join(data))
            event, data = None, []
            continue
        if line.startswith(":"):
            continue
        name, _, value = line.partition(":")
        value = value.removeprefix(" ")
        if name == "event":
            event = value
        elif name == "data":
            data.append(value)
    if data:
        yield SSEEvent(event, "\n".join(data))
