from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ..shared.kernel import FailureKind, Format, Usage
from .dialect import StandardDialect, _int

__all__ = ["DIALECTS", "DeepSeekDialect", "OpenAIDialect"]


class DeepSeekDialect(StandardDialect):
    def usage(self, fmt: Format, raw: Mapping[str, Any]) -> Usage:
        if fmt is Format.OPENAI and "prompt_cache_hit_tokens" in raw:
            hit = _int(raw.get("prompt_cache_hit_tokens"))
            prompt = _int(raw.get("prompt_tokens"))
            miss = raw.get("prompt_cache_miss_tokens")
            return Usage(
                input=_int(miss) if miss is not None else max(prompt - hit, 0),
                cache_hit=hit,
                output=_int(raw.get("completion_tokens")),
            )
        return super().usage(fmt, raw)


class OpenAIDialect(StandardDialect):
    def _kind(self, status: int | None, kind: str, code: str) -> FailureKind:
        if "insufficient_quota" in (kind, code):
            return FailureKind.NO_BALANCE
        return super()._kind(status, kind, code)


DIALECTS: dict[str, type[StandardDialect]] = {
    "deepseek": DeepSeekDialect,
    "openai": OpenAIDialect,
    "azure": OpenAIDialect,
}
