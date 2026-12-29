from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import SecretStr

from ..lifecycle.runtime import SandboxGone

__all__ = [
    "ACCOUNT_HOME",
    "AGENT_NAME_ENV",
    "ENV_FILE",
    "THREAD_ENV",
    "CommandGone",
    "CommandSpec",
    "CommandStatus",
    "ExecdRejected",
    "ExecdUnreachable",
    "FileEntry",
    "HomeSecrets",
    "LogChunk",
    "ResourceUsage",
    "SandboxActivity",
    "SandboxEnv",
    "SandboxGone",
    "SecretFile",
    "SubmitUnknown",
    "UsageScope",
    "agent_env",
]

AGENT_NAME_ENV = "ATLAS_AGENT_NAME"
THREAD_ENV = "ATLAS_THREAD_ID"
LOCALE_ENV = "ATLAS_LOCALE"

ACCOUNT_HOME = "/home/agent"


def agent_env(name: str, thread: UUID, locale: str) -> dict[str, str]:
    env = {THREAD_ENV: str(thread), LOCALE_ENV: locale}
    return {AGENT_NAME_ENV: name, **env} if name else env


class CommandGone(LookupError):
    pass


class SubmitUnknown(RuntimeError):
    pass


class ExecdUnreachable(ConnectionError):
    pass


class ExecdRejected(RuntimeError):
    pass


@dataclass(frozen=True)
class CommandSpec:
    command: str
    cwd: str
    timeout_s: int | None = None
    env: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class LogChunk:
    data: bytes
    cursor: int


@dataclass(frozen=True)
class CommandStatus:
    running: bool
    exit_code: int | None
    error: str | None

    def failed_to_start(self) -> bool:
        return not self.running and self.exit_code is None and bool(self.error)


UsageScope = Literal["sandbox", "node"]


@dataclass(frozen=True)
class ResourceUsage:
    cpu_pct: float
    scope: UsageScope

    def per_sandbox(self) -> bool:
        return self.scope == "sandbox"


@dataclass(frozen=True)
class SandboxActivity:
    running: frozenset[str]
    last_active_at: datetime

    def busy(self) -> bool:
        return bool(self.running)

    def idle_for(self, now: datetime) -> float:
        return max(0.0, (now - self.last_active_at).total_seconds())


@dataclass(frozen=True)
class FileEntry:
    path: str
    size: int


@dataclass(frozen=True)
class SecretFile:
    name: str
    content: SecretStr
    mode: int = 600


@dataclass(frozen=True)
class HomeSecrets:
    dir: str
    files: tuple[SecretFile, ...] = ()
    include: tuple[str, str] | None = None
    placed: tuple[SecretFile, ...] = ()
    manifest: str | None = None

    def empty(self) -> bool:
        return not self.files and not self.placed


ENV_FILE = "/tmp/.execd/env"


@dataclass(frozen=True)
class SandboxEnv:
    vars: Mapping[str, SecretStr] = field(default_factory=dict)

    def empty(self) -> bool:
        return not self.vars

    def names(self) -> tuple[str, ...]:
        return tuple(self.vars)
