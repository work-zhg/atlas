from __future__ import annotations

from collections.abc import Iterable

from ..errors import Invalid
from .base import ChannelAdapter
from .spec import ChannelSpec

__all__ = ["ChannelRegistry"]


class ChannelRegistry:
    def __init__(self, adapters: Iterable[ChannelAdapter]) -> None:
        self._adapters = {a.spec.code: a for a in adapters}

    def get(self, code: str) -> ChannelAdapter:
        adapter = self._adapters.get(code)
        if adapter is None:
            raise Invalid("CHANNEL_UNKNOWN", f"没有「{code}」这个渠道")
        return adapter

    def specs(self) -> list[ChannelSpec]:
        return [a.spec for a in self._adapters.values()]

    async def aclose(self) -> None:
        for adapter in self._adapters.values():
            await adapter.aclose()
