from __future__ import annotations

from typing import Protocol

__all__ = ["MessageChannel"]


class MessageChannel(Protocol):
    async def send(self, text: str) -> None: ...

    async def receive(self) -> str | None: ...
