from __future__ import annotations

import asyncio
import contextlib
import logging
from typing import Any

from atlas_host import HEADER_SESSION, LEGACY_HEADER_SESSION, SUBPROTOCOL_V1
from atlas_jsonrpc import ChannelClosed, NotificationHandler, RequestHandler, RpcEndpoint
from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import ConnectionClosed

__all__ = ["HostClient", "HostUnreachable"]

logger = logging.getLogger(__name__)

MAX_MESSAGE_BYTES = 32 * 1024 * 1024


class HostUnreachable(RuntimeError):
    pass


class _WsChannel:
    def __init__(self, ws: ClientConnection) -> None:
        self._ws = ws

    async def send(self, text: str) -> None:
        try:
            await self._ws.send(text)
        except ConnectionClosed as exc:
            raise ChannelClosed("上游连接已关闭") from exc

    async def receive(self) -> str | None:
        try:
            message = await self._ws.recv()
        except ConnectionClosed:
            return None
        return message if isinstance(message, str) else message.decode()


class HostClient:
    def __init__(
        self,
        url: str,
        *,
        token: str,
        session_id: str,
        on_notification: NotificationHandler,
        on_request: RequestHandler,
        connect_timeout_s: float = 10.0,
    ) -> None:
        self._url = url
        self._token = token
        self._session_id = session_id
        self._on_notification = on_notification
        self._on_request = on_request
        self._connect_timeout_s = connect_timeout_s
        self._ws: ClientConnection | None = None
        self._endpoint: RpcEndpoint | None = None
        self._reader: asyncio.Task[None] | None = None

    async def __aenter__(self) -> HostClient:
        try:
            async with asyncio.timeout(self._connect_timeout_s):
                self._ws = await connect(
                    self._url,
                    additional_headers={
                        "Authorization": f"Bearer {self._token}",
                        HEADER_SESSION: self._session_id,
                        LEGACY_HEADER_SESSION: self._session_id,
                    },
                    subprotocols=[SUBPROTOCOL_V1],  # type: ignore[list-item]
                    compression=None,
                    max_size=MAX_MESSAGE_BYTES,
                    ping_interval=20,
                    ping_timeout=20,
                    proxy=None,
                )
        except Exception as exc:
            msg = f"连不上 bridge（{self._url}）：{exc}"
            raise HostUnreachable(msg) from exc
        self._endpoint = RpcEndpoint(
            _WsChannel(self._ws),
            name="bridge",
            on_request=self._on_request,
            on_notification=self._on_notification,
        )
        self._reader = asyncio.create_task(self._endpoint.run(), name="host-client-read")
        return self

    async def __aexit__(self, *_exc: object) -> None:
        if self._ws is not None:
            with contextlib.suppress(Exception):
                await self._ws.close()
        if self._reader is not None:
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await asyncio.wait_for(self._reader, 5)

    @property
    def closed(self) -> bool:
        return self._endpoint is None or self._endpoint.closed

    @property
    def close_code(self) -> int | None:
        return self._ws.close_code if self._ws is not None else None

    async def wait_closed(self) -> None:
        if self._reader is not None:
            await asyncio.shield(self._reader)

    async def request(self, method: str, params: dict[str, Any], *, timeout: float) -> Any:
        assert self._endpoint is not None, "先进入 async with"
        return await self._endpoint.request(method, params, timeout=timeout)

    async def notify(self, method: str, params: dict[str, Any]) -> None:
        assert self._endpoint is not None, "先进入 async with"
        await self._endpoint.notify(method, params)
