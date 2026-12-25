from __future__ import annotations

from enum import StrEnum

__all__ = ["SandboxState"]


class SandboxState(StrEnum):
    PENDING = "Pending"
    PAUSING = "Pausing"
    RESUMING = "Resuming"
    ALLOCATED = "Allocated"
    RUNNING = "Running"
    PAUSED = "Paused"
    STOPPING = "Stopping"
    TERMINATED = "Terminated"
    FAILED = "Failed"
    UNKNOWN = "Unknown"

    @classmethod
    def parse(cls, raw: object) -> SandboxState:
        try:
            return cls(str(raw))
        except ValueError:
            return cls.UNKNOWN

    @property
    def settling(self) -> bool:
        return self in (SandboxState.PENDING, SandboxState.PAUSING, SandboxState.RESUMING)

    @property
    def usable(self) -> bool:
        return self in (SandboxState.ALLOCATED, SandboxState.RUNNING)

    @property
    def leaving(self) -> bool:
        return self in (SandboxState.STOPPING, SandboxState.TERMINATED)

    @property
    def broken(self) -> bool:
        return self is SandboxState.FAILED
