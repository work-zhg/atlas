from __future__ import annotations

from atlas_engine.contracts.errors import UnsupportedProtocol
from atlas_engine.i18n import t
from atlas_engine.model.adapter import ProtocolAdapter
from atlas_engine.model.anthropic import AnthropicAdapter
from atlas_engine.model.openai import OpenAIAdapter

__all__ = ["adapter_for", "speaks"]

_ADAPTERS: dict[str, ProtocolAdapter] = {
    adapter.mark: adapter for adapter in (AnthropicAdapter(), OpenAIAdapter())
}


def speaks(mark: str | None) -> bool:
    return mark in _ADAPTERS


def adapter_for(mark: str | None) -> ProtocolAdapter:
    adapter = _ADAPTERS.get(mark or "")
    if adapter is None:
        raise UnsupportedProtocol(t("model.protocolUnsupported"), protocol=mark or "")
    return adapter
