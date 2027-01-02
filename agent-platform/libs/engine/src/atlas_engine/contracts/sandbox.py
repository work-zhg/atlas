from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from typing import Any, Literal, NotRequired, Protocol, TypedDict, runtime_checkable

__all__ = [
    "DEFAULT_WORKDIR",
    "ExecuteArtifact",
    "ExecuteResponse",
    "SandboxErrorKind",
    "SandboxProtocol",
    "SandboxUnavailable",
]

type Begin = Callable[[Mapping[str, Any]], Awaitable[None]]

SandboxErrorKind = Literal["unavailable", "lost", "result_unknown"]


class SandboxUnavailable(RuntimeError):
    def __init__(self, message: str, *, kind: SandboxErrorKind = "unavailable") -> None:
        super().__init__(message)
        self.kind: SandboxErrorKind = kind


@dataclass
class ExecuteResponse:
    output: str

    exit_code: int | None = None

    truncated: bool = False

    rebuilt: bool = False

    stopped: bool = False


class ExecuteArtifact(TypedDict):
    exit_code: NotRequired[int]

    sandbox_rebuilt: NotRequired[bool]

    sandbox_error: NotRequired[SandboxErrorKind]


DEFAULT_WORKDIR = "/workspace"


@runtime_checkable
class SandboxProtocol(Protocol):
    @property
    def id(self) -> str: ...

    async def aexecute(
        self,
        command: str,
        *,
        timeout: int | None = None,
        cwd: str | None = None,
        begin: Begin | None = None,
        stop: asyncio.Event | None = None,
    ) -> ExecuteResponse: ...

    async def aattach(
        self, mark: Mapping[str, Any], *, stop: asyncio.Event | None = None
    ) -> ExecuteResponse: ...
