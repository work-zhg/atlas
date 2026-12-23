"""造模型的接缝：会话标题、上下文摘要、记忆补抽和 Run 执行器共用同一个，测试注入一次就都换掉。"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Protocol

__all__ = ["ModelBuilder"]


class ModelBuilder(Protocol):
    def __call__(
        self,
        model_spec: Any,
        *,
        base_url: str,
        api_key: str,
        headers: Mapping[str, str] | None = None,
    ) -> Any: ...
