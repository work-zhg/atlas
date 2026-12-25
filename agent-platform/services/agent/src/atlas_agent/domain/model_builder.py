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
