from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import Sequence
from dataclasses import dataclass
from enum import Enum
from typing import TYPE_CHECKING, Any
from uuid import UUID

from starlette.websockets import WebSocket, WebSocketDisconnect, WebSocketState

from ..db.models import Thread
from ..db.session import fetch_one
from ..i18n import t
from ..sandbox.base.execution.channels import ChannelUnavailable, SandboxChannels
from ..sandbox.base.lifecycle.runtime import SandboxGone
from .daemon import DaemonClient, DaemonError, ViewKey
from .host import BrowserHosts, screen_of

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

__all__ = [
    "CloseReason",
    "DeviceView",
    "LiveView",
    "ViewAccess",
    "ViewDenied",
    "ViewKeepAlive",
    "ViewTarget",
]

logger = logging.getLogger(__name__)

VIEW_PATH = "/websockify"


class CloseReason(Enum):
    NOT_OWNER = (4403, t("browser.viewCreatorOnly"))
    NO_BROWSER = (4404, t("browser.notRunning"))
    NO_SCREEN = (4404, t("browser.neverUsed"))
    SANDBOX_GONE = (4410, t("sandbox.gone"))
    UPSTREAM_CLOSED = (4502, t("browser.viewClosed"))
    DEVICE_OFFLINE = (4503, t("device.yoursOffline"))
    DEVICE_REFUSED = (4403, t("device.viewRefused"))

    @property
    def code(self) -> int:
        return self.value[0]

    @property
    def text(self) -> str:
        return self.value[1]


class ViewDenied(Exception):
    def __init__(self, reason: CloseReason) -> None:
        super().__init__(reason.text)
        self.reason = reason


@dataclass(frozen=True)
class ViewTarget:
    sandbox_uuid: UUID
    port: int
    headers: dict[str, str]
    token: str

    @property
    def path(self) -> str:
        return f"{VIEW_PATH}?token={self.token}"


class ViewAccess:
    def __init__(self, hosts: BrowserHosts, keys: ViewKey, port: int, daemon: DaemonClient) -> None:
        self._hosts = hosts
        self._keys = keys
        self._port = port
        self._daemon = daemon

    async def check(self, session: AsyncSession, user: UUID, thread_uuid: UUID) -> ViewTarget:
        thread = await fetch_one(session, Thread, Thread.thread_uuid == thread_uuid)
        if thread is None or not (thread.owned_by_agent or thread.created_by_uuid == user):
            raise ViewDenied(CloseReason.NOT_OWNER)
        ref = await self._hosts.current(thread)
        if ref is None:
            raise ViewDenied(CloseReason.NO_BROWSER)
        try:
            token = await self._daemon.screen_token(ref, screen_of(thread))
        except DaemonError as exc:
            raise ViewDenied(CloseReason.NO_BROWSER) from exc
        if token is None:
            raise ViewDenied(CloseReason.NO_SCREEN)
        return ViewTarget(
            ref.sandbox_uuid, self._port, self._keys.auth_header(ref.sandbox_uuid), token
        )


class ViewKeepAlive:
    def __init__(self, channels: SandboxChannels, *, interval_s: float = 60.0) -> None:
        self._channels = channels
        self._interval_s = interval_s

    async def run(self, sandbox_uuid: UUID) -> None:
        while True:
            try:
                await self._channels.keep_alive(sandbox_uuid)
            except Exception:
                logger.warning("给沙箱 %s 记活动失败", sandbox_uuid, exc_info=True)
            await asyncio.sleep(self._interval_s)


class ViewRelay:
    async def pipe(self, client: WebSocket, upstream: Any) -> CloseReason | None:
        async def down() -> CloseReason:
            async for frame in upstream:
                if isinstance(frame, bytes):
                    await client.send_bytes(frame)
                else:
                    await client.send_text(frame)
            return CloseReason.UPSTREAM_CLOSED

        async def up() -> None:
            while True:
                message = await client.receive()
                if message["type"] == "websocket.disconnect":
                    return
                if (data := message.get("bytes")) is not None:
                    await upstream.send(data)
                elif (text := message.get("text")) is not None:
                    await upstream.send(text)

        tasks = [asyncio.create_task(down()), asyncio.create_task(up())]
        try:
            done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for task in tasks:
                task.cancel()
            for task in tasks:
                with contextlib.suppress(asyncio.CancelledError, Exception):
                    await task
        first = done.pop()
        try:
            return first.result()
        except (WebSocketDisconnect, ConnectionError):
            return None
        except Exception:
            return CloseReason.UPSTREAM_CLOSED


class LiveView:
    def __init__(
        self,
        access: ViewAccess,
        channels: SandboxChannels,
        *,
        keep_alive: ViewKeepAlive | None = None,
    ) -> None:
        self._access = access
        self._channels = channels
        self._alive = keep_alive or ViewKeepAlive(channels)
        self._relay = ViewRelay()

    async def check(self, session: AsyncSession, user: UUID, thread_uuid: UUID) -> ViewTarget:
        return await self._access.check(session, user, thread_uuid)

    async def connect(
        self, client: WebSocket, target: ViewTarget, *, subprotocols: Sequence[str] = ()
    ) -> None:
        try:
            async with self._channels.open_ws(
                target.sandbox_uuid,
                target.port,
                path=target.path,
                headers=target.headers,
                subprotocols=subprotocols,
            ) as upstream:
                await client.accept(subprotocol=upstream.subprotocol)
                alive = asyncio.create_task(self._alive.run(target.sandbox_uuid))
                try:
                    reason = await self._relay.pipe(client, upstream)
                finally:
                    alive.cancel()
                    with contextlib.suppress(asyncio.CancelledError):
                        await alive
        except SandboxGone:
            await close(client, CloseReason.SANDBOX_GONE)
            return
        except ChannelUnavailable:
            logger.info("连不上沙箱 %s 的画面服务", target.sandbox_uuid, exc_info=True)
            await close(client, CloseReason.NO_BROWSER)
            return
        if reason is not None:
            await close(client, reason)


class DeviceView:
    def __init__(self, relay: ViewRelay | None = None) -> None:
        self._relay = relay or ViewRelay()

    async def connect(
        self, client: WebSocket, route: Any, *, subprotocols: Sequence[str] = ()
    ) -> None:
        from websockets.asyncio.client import connect
        from websockets.exceptions import InvalidHandshake

        headers = {"Authorization": f"Bearer {route.token}"} if route.token else {}
        try:
            async with connect(
                route.url,
                additional_headers=headers,
                proxy=None,
                compression=None,
                max_size=None,
                open_timeout=15,
            ) as upstream:
                await client.accept(subprotocol="binary" if "binary" in subprotocols else None)
                reason = await self._relay.pipe(client, upstream)
                if reason is CloseReason.UPSTREAM_CLOSED:
                    reason = device_close(upstream.close_code, upstream.close_reason or "")
        except (OSError, InvalidHandshake, TimeoutError):
            logger.info("连不上设备网关的画面流：%s", route.url, exc_info=True)
            await close(client, CloseReason.DEVICE_OFFLINE)
            return
        if reason is not None:
            await close(client, reason)


def device_close(code: int | None, reason: str) -> CloseReason:
    if code == 4403:
        return CloseReason.DEVICE_REFUSED
    if code == 4405:
        return CloseReason.NO_BROWSER
    if code == 4404:
        return CloseReason.NO_BROWSER if "没在运行" in reason else CloseReason.NO_SCREEN
    if code == 1001:
        return CloseReason.DEVICE_OFFLINE
    return CloseReason.UPSTREAM_CLOSED


async def close(client: WebSocket, reason: CloseReason) -> None:
    with contextlib.suppress(Exception):
        if client.application_state is WebSocketState.CONNECTING:
            await client.accept()
        if client.application_state is WebSocketState.CONNECTED:
            await client.close(code=reason.code, reason=reason.text)
