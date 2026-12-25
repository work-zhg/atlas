from __future__ import annotations

import asyncio
from collections.abc import Callable
from typing import Any, Literal, Protocol

from atlas_host import (
    Model,
    OpenParams,
    OpenResult,
    SessionState,
    TurnCancelResult,
    TurnRef,
    TurnStartParams,
    TurnStartResult,
)

__all__ = ["MessageKind", "SessionCommands", "UpstreamOutbox"]

MessageKind = Literal["control", "data"]


class UpstreamOutbox(Protocol):
    def put_notification(
        self, method: str, build: Callable[[int], Model], *, kind: MessageKind
    ) -> int: ...

    def put_request(
        self, method: str, build: Callable[[int], Model], *, request_id: int
    ) -> int: ...

    def answered(self, request_id: int) -> None: ...

    async def wait_writable(self) -> None: ...


class SessionCommands(Protocol):
    ended: asyncio.Event

    def readiness(self) -> tuple[bool, str]: ...

    async def open(self, params: OpenParams) -> OpenResult: ...

    async def start_turn(self, params: TurnStartParams) -> TurnStartResult: ...

    def cancel_turn(self, turn_id: str) -> TurnCancelResult: ...

    async def close(self) -> None: ...

    def snapshot(self, bridge_instance: str) -> tuple[SessionState, TurnRef | None]: ...

    def answer_permission(self, ask_id: int, result: Any = None, error: Any = None) -> None: ...

    def upstream_changed(self, connected: bool) -> None: ...
