from __future__ import annotations

from typing import Protocol

__all__ = ["NotifyChannel"]


class NotifyChannel(Protocol):
    code: str

    async def send(self, account: str, message: str, link: str) -> None: ...
