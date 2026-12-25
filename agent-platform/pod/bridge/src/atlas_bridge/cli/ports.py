from __future__ import annotations

from typing import Any, Protocol

from atlas_host import FailCause

from .client import AcpClient, Negotiated

__all__ = ["CliEvents", "CliPort"]


class CliEvents(Protocol):
    async def on_update(self, raw: dict[str, Any]) -> None: ...

    async def on_permission_request(self, raw: dict[str, Any]) -> dict[str, Any]: ...

    def on_cli_lost(self, cause: FailCause) -> None: ...


class CliPort(Protocol):
    def bind(self, events: CliEvents) -> None: ...

    async def boot(self) -> Negotiated: ...

    async def restart(self, cause: str) -> Negotiated: ...

    async def shutdown(self) -> None: ...

    @property
    def restarts(self) -> int: ...

    @property
    def client(self) -> AcpClient: ...

    @property
    def negotiated(self) -> Negotiated: ...
