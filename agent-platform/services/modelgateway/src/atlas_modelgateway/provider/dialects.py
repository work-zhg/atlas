"""和标准写法不一样的供应商：只覆盖回答这一侧不一样的那几个方法（用量字段、报错归类）。

★ 各家的写法以各家文档和实测为准；发现新的差异就在这里加，别的领域不用动。
★ 请求参数的写法（思考、力度……）不在这里：是数据，见 shared/params.py 的写法（ParamStyle）。
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ..shared.kernel import FailureKind, Format, Usage
from .dialect import StandardDialect, _int

__all__ = ["DIALECTS", "DeepSeekDialect", "OpenAIDialect"]


class DeepSeekDialect(StandardDialect):
    """DeepSeek 的 OpenAI 格式接口把缓存命中放在自己的字段里：

    prompt_tokens = prompt_cache_hit_tokens + prompt_cache_miss_tokens。按标准字段读，命中是 0，
    费用会按全部未命中算（一次智能体调用能多算 5 倍多）。
    """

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
    """OpenAI 额度用完回的是 429 加 insufficient_quota：意思是余额不足，不是限流。

    当成限流的话，线路每分钟冷却一次、再撞一次；归成余额不足，账号标异常、等充值。
    """

    def _kind(self, status: int | None, kind: str, code: str) -> FailureKind:
        if "insufficient_quota" in (kind, code):
            return FailureKind.NO_BALANCE
        return super()._kind(status, kind, code)


#: 供应商 → 方言；没写的用 StandardDialect
DIALECTS: dict[str, type[StandardDialect]] = {
    "deepseek": DeepSeekDialect,
    "openai": OpenAIDialect,
    "azure": OpenAIDialect,
}
