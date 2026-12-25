from __future__ import annotations

from collections.abc import AsyncIterator, Mapping, Sequence
from contextlib import asynccontextmanager
from typing import TYPE_CHECKING, Protocol
from uuid import UUID

from websockets.asyncio.client import ClientConnection, connect

from ..lifecycle.server import Endpoint

if TYPE_CHECKING:
    from .ledger import ActivityLedger

__all__ = ["ChannelUnavailable", "EndpointProvider", "SandboxChannels"]


class ChannelUnavailable(ConnectionError):
    pass


class EndpointProvider(Protocol):
    async def endpoint(self, sandbox_uuid: UUID, port: int) -> Endpoint: ...


class SandboxChannels:
    def __init__(
        self, runtime: EndpointProvider, ledger: ActivityLedger, *, connect_timeout_s: float = 10.0
    ) -> None:
        self._runtime = runtime
        self._ledger = ledger
        self._timeout = connect_timeout_s

    @asynccontextmanager
    async def open_ws(
        self,
        sandbox_uuid: UUID,
        port: int,
        *,
        path: str = "/",
        headers: Mapping[str, str] | None = None,
        subprotocols: Sequence[str] = (),
    ) -> AsyncIterator[ClientConnection]:
        ep = await self._runtime.endpoint(sandbox_uuid, port)
        url = "ws://" + ep.url.removeprefix("http://").rstrip("/") + path
        try:
            ws = await connect(
                url,
                additional_headers={**ep.headers, **(headers or {})},
                subprotocols=list(subprotocols) or None,  # type: ignore[arg-type]
                compression=None,
                max_size=None,
                open_timeout=self._timeout,
                proxy=None,
            )
        except Exception as exc:
            raise ChannelUnavailable(f"连不上沙箱 {sandbox_uuid} 的端口 {port}：{exc}") from exc
        try:
            yield ws
        finally:
            await ws.close()

    async def keep_alive(self, sandbox_uuid: UUID) -> None:
        await self._ledger.touch(sandbox_uuid)
