from __future__ import annotations

from typing import Protocol

from .model import Bot

__all__ = ["StateSink"]


class StateSink(Protocol):
    async def changed(self, bot: Bot) -> None: ...
