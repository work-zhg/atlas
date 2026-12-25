from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel

__all__ = ["ToolContent", "ToolResult", "ToolSpec"]

ToolContent = str | list[dict[str, Any]]


@dataclass(frozen=True)
class ToolResult:
    content: ToolContent
    artifact: Any = None
    is_error: bool = False


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    parameters: type[BaseModel] | dict[str, Any]
    call: Callable[..., Awaitable[ToolResult | str]]
    annotations: Mapping[str, Any] = field(default_factory=dict)
