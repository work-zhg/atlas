from __future__ import annotations

from collections.abc import Iterable

from ..errors import Invalid
from ..i18n import t
from .base import ChannelAdapter
from .spec import ChannelKind, ChannelSpec

__all__ = ["ChannelRegistry"]


class ChannelRegistry:
    def __init__(self, adapters: Iterable[ChannelAdapter]) -> None:
        self._adapters = {a.spec.code: a for a in adapters}

    def get(self, code: str) -> ChannelAdapter:
        adapter = self._adapters.get(code)
        if adapter is None:
            raise Invalid("CHANNEL_UNKNOWN", t("channel.unknown", code=code))
        return adapter

    def specs(self, kind: ChannelKind | None = None) -> list[ChannelSpec]:
        return [a.spec for a in self._adapters.values() if kind in (None, a.spec.kind)]

    def codes(self, kind: ChannelKind) -> list[str]:
        return [s.code for s in self.specs(kind)]

    async def aclose(self) -> None:
        for adapter in self._adapters.values():
            await adapter.aclose()
