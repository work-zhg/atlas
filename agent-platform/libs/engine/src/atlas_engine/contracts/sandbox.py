from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, NotRequired, Protocol, runtime_checkable

from typing_extensions import TypedDict

__all__ = [
    "DEFAULT_WORKDIR",
    "ExecuteArtifact",
    "ExecuteResponse",
    "SandboxErrorKind",
    "SandboxProtocol",
    "SandboxUnavailable",
]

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


class ExecuteArtifact(TypedDict):
    exit_code: NotRequired[int]

    sandbox_rebuilt: NotRequired[bool]

    sandbox_error: NotRequired[SandboxErrorKind]


DEFAULT_WORKDIR = "/workspace"


@runtime_checkable
class SandboxProtocol(Protocol):
    @property
    def id(self) -> str: ...

    def execute(
        self, command: str, *, timeout: int | None = None, cwd: str | None = None
    ) -> ExecuteResponse: ...

    async def aexecute(
        self,
        command: str,
        *,
        timeout: int | None = None,
        cwd: str | None = None,
        exec_id: str | None = None,
    ) -> ExecuteResponse: ...
