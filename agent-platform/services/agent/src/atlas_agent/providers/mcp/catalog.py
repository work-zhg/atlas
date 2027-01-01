from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Any, Protocol

from atlas_engine.contracts.mcp_naming import model_name
from atlas_engine.runtime.tools import estimate_definition

from ...errors import CapabilityUnavailable
from .config import McpServerConfig

__all__ = [
    "McpCatalog",
    "McpToolDef",
    "McpUnavailable",
    "ServerSnapshot",
    "describe_error",
    "root_causes",
]


class McpUnavailable(CapabilityUnavailable):
    pass


@dataclass(frozen=True)
class McpToolDef:
    server: str
    name: str
    description: str
    input_schema: dict[str, Any]
    annotations: dict[str, Any] | None = None
    digest: str = ""
    issues: tuple[str, ...] = ()

    @property
    def model_name(self) -> str | None:
        return model_name(self.server, self.name)

    @property
    def usable(self) -> bool:
        return not self.issues

    @property
    def tokens(self) -> int:
        return estimate_definition(self.name, self.description, self.input_schema)


@dataclass(frozen=True)
class ServerSnapshot:
    server: str
    tools: tuple[McpToolDef, ...]
    content_hash: str
    fetched_at: float
    error: str | None = None
    changed_at: float | None = None
    previous: tuple[McpToolDef, ...] = ()
    removed: tuple[str, ...] = ()

    def tool(self, name: str) -> McpToolDef | None:
        return next((t for t in self.tools if t.name == name), None)


class McpCatalog(Protocol):
    def servers(self) -> list[McpServerConfig]: ...

    def server(self, name: str) -> McpServerConfig | None: ...

    def snapshot(self, name: str) -> ServerSnapshot: ...


def root_causes(exc: BaseException) -> list[BaseException]:
    if isinstance(exc, BaseExceptionGroup):
        return [root for sub in exc.exceptions for root in root_causes(sub)]
    cause = exc.__cause__
    if cause is not None and not isinstance(cause, asyncio.CancelledError):
        return root_causes(cause)
    return [exc]


def describe_error(exc: BaseException) -> str:
    root = root_causes(exc)[0]
    return f"{type(root).__name__}: {root}"[:500]
