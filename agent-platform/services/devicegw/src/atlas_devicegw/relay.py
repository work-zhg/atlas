from __future__ import annotations

import asyncio
import contextlib
import json
import logging
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass
from typing import Any

from atlas_base import heard, localize
from atlas_devicelink import (
    BROWSER,
    FILE,
    GOING_AWAY,
    INTERNAL_ERROR,
    NORMAL,
    SESSION,
    VIEW,
    Channel,
    ChannelClosed,
)
from atlas_servicekit import ErrorBody
from fastapi import WebSocket
from fastapi.responses import JSONResponse, Response, StreamingResponse
from pydantic import BaseModel, Field
from starlette.websockets import WebSocketDisconnect

from .binding import SessionBinding
from .capability import SessionRegistry
from .i18n import t
from .link import LinkServer, fit_reason

__all__ = [
    "BrowserRelay",
    "ClosePolicy",
    "FileHead",
    "FileRelay",
    "FileRequest",
    "HostRelay",
    "LaunchResolver",
    "Pipe",
    "ViewRelay",
]

logger = logging.getLogger(__name__)

SUBPROTOCOL = "atlas.host.v1"
HEADER_SESSION = "x-session-id"
SESSION_GONE = 4410
SUPERSEDED = 4409
DEVICE_REJECTED = 4403
FILE_HEAD_TIMEOUT_S = 30.0
BROWSER_TIMEOUT_S = 120.0


class ClosePolicy:
    PASS_THROUGH = frozenset({NORMAL, SESSION_GONE, SUPERSEDED, DEVICE_REJECTED})

    @classmethod
    def to_server(cls, code: int | None, reason: str) -> tuple[int, str]:
        if code in cls.PASS_THROUGH:
            assert code is not None
            return code, reason
        return GOING_AWAY, reason or localize(t("device.lost"))


class LaunchResolver:
    def __init__(self, registry: SessionRegistry) -> None:
        self._registry = registry

    def resolve(self, binding: SessionBinding) -> dict[str, Any]:
        launch = {k: v for k, v in binding.launch.items() if k != "model"}
        launch["thread"] = binding.thread
        model = binding.launch.get("model")
        if model:
            launch["model_env"] = {
                "base_url": self._registry.endpoint(model["upstream"]),
                "token": binding.token.value,
                "model": model["model"],
                "small_model": model.get("small_model") or model["model"],
                "prompt_cache": bool(model.get("prompt_cache", True)),
                "headers": model.get("headers") or {},
            }
        return launch


class HostRelay:
    def __init__(
        self, links: LinkServer, registry: SessionRegistry, *, internal_token: str = ""
    ) -> None:
        self._links = links
        self._registry = registry
        self._resolver = LaunchResolver(registry)
        self._token = internal_token

    async def serve(self, ws: WebSocket, thread: str) -> None:
        if self._token and _bearer(ws) != self._token:
            await ws.close(4401)
            return
        if ws.headers.get(HEADER_SESSION) != thread:
            await ws.close(4403)
            return
        offered = ws.scope.get("subprotocols") or []
        await ws.accept(subprotocol=SUBPROTOCOL if SUBPROTOCOL in offered else None)
        binding = await self._registry.get(thread)
        if binding is None:
            await ws.close(INTERNAL_ERROR, localize(t("session.notRegistered")))
            return
        link = self._links.local(binding.device)
        if link is None:
            await ws.close(GOING_AWAY, localize(t("device.elsewhere")))
            return
        try:
            channel = await link.open_channel(SESSION, self._resolver.resolve(binding))
        except ConnectionError:
            await ws.close(GOING_AWAY, localize(t("device.lost")))
            return
        await Pipe().run(ws, channel)


class Pipe:
    def __init__(
        self, to_server: Callable[[int | None, str], tuple[int, str]] = ClosePolicy.to_server
    ) -> None:
        self._to_server = to_server

    async def run(self, ws: WebSocket, channel: Channel) -> None:
        async def from_server() -> None:
            while True:
                try:
                    msg = await ws.receive()
                except (WebSocketDisconnect, RuntimeError):
                    return
                if msg["type"] == "websocket.disconnect":
                    return
                payload = msg.get("text")
                payload = payload if payload is not None else msg.get("bytes")
                if payload is None:
                    continue
                try:
                    await channel.send(payload)
                except ChannelClosed:
                    return

        async def from_device() -> None:
            async for item in channel:
                if isinstance(item, str):
                    await ws.send_text(item)
                else:
                    await ws.send_bytes(item)

        server_task = asyncio.create_task(from_server())
        device_task = asyncio.create_task(from_device())
        try:
            done, _ = await asyncio.wait(
                {server_task, device_task}, return_when=asyncio.FIRST_COMPLETED
            )
        finally:
            for task in (server_task, device_task):
                task.cancel()
            await asyncio.gather(server_task, device_task, return_exceptions=True)
        if server_task in done:
            await channel.close(NORMAL, "Agent 服务断开")
            return
        code, reason = self._to_server(channel.close_code, channel.close_reason)
        with contextlib.suppress(Exception):
            await ws.close(code, fit_reason(reason))


class FileRequest(BaseModel):
    """文件流的开流头：要做什么、在哪个项目目录、读哪个文件。路径能不能读由连接器判。"""

    op: str = Field(pattern="^(changes|list|roots|fetch)$")
    project_dir: str = ""
    path: str = ""
    byte_range: str | None = None
    if_none_match: str | None = None


@dataclass(frozen=True)
class FileHead:
    status: int
    headers: dict[str, str]
    body: Any = None

    @classmethod
    def parse(cls, first: str | bytes) -> FileHead:
        raw = json.loads(first)
        return cls(
            status=int(raw.get("status", 500)),
            headers={k: str(v) for k, v in (raw.get("headers") or {}).items()},
            body=raw.get("body"),
        )


class FileRelay:
    def __init__(self, links: LinkServer) -> None:
        self._links = links

    async def request(self, device: str, body: FileRequest) -> Response:
        link = self._links.local(device)
        if link is None:
            return _offline()
        try:
            channel = await link.open_channel(FILE, body.model_dump())
            first = await asyncio.wait_for(channel.receive(), FILE_HEAD_TIMEOUT_S)
        except (ConnectionError, TimeoutError):
            return _offline()
        if first is None:
            if channel.close_code == GOING_AWAY:
                return _offline()
            return _silent(channel)
        head = FileHead.parse(first)
        if body.op != "fetch" or head.status not in (200, 206):
            await channel.close()
        if head.status >= 400:
            return _refused(head.status, head.body)
        if body.op != "fetch":
            return JSONResponse(head.body, status_code=head.status)
        if head.status not in (200, 206):
            return Response(status_code=head.status, headers=head.headers)
        return StreamingResponse(_chunks(channel), status_code=head.status, headers=head.headers)


async def _chunks(channel: Channel) -> AsyncIterator[bytes]:
    try:
        async for item in channel:
            yield item.encode() if isinstance(item, str) else item
    finally:
        await channel.close()


class BrowserRelay:
    def __init__(self, links: LinkServer) -> None:
        self._links = links

    async def request(self, device: str, body: dict[str, Any]) -> Response:
        link = self._links.local(device)
        if link is None:
            return _offline()
        try:
            channel = await link.open_channel(BROWSER, body)
        except ConnectionError:
            return _offline()
        try:
            first = await asyncio.wait_for(channel.receive(), BROWSER_TIMEOUT_S)
        except TimeoutError:
            message = t("browser.timeout", count=int(BROWSER_TIMEOUT_S))
            return ErrorBody.new("DEVICE_TIMEOUT", message).response(504)
        finally:
            await channel.close()
        if first is None:
            if channel.close_code == GOING_AWAY:
                return _offline()
            return _silent(channel)
        head = json.loads(first)
        status, answer = int(head.get("status", 500)), head.get("body")
        return _refused(status, answer) if status >= 400 else JSONResponse(answer, status)


class ViewRelay:
    def __init__(self, links: LinkServer, *, internal_token: str = "") -> None:
        self._links = links
        self._token = internal_token

    async def serve(self, ws: WebSocket, device: str, thread: str, screen: str) -> None:
        if self._token and _bearer(ws) != self._token:
            await ws.close(4401)
            return
        await ws.accept()
        link = self._links.local(device)
        if link is None:
            await ws.close(GOING_AWAY, localize(t("computer.offline")))
            return
        try:
            channel = await link.open_channel(VIEW, {"thread": thread, "screen": screen})
        except ConnectionError:
            await ws.close(GOING_AWAY, localize(t("computer.lost")))
            return
        await Pipe(_view_close).run(ws, channel)


def _view_close(code: int | None, reason: str) -> tuple[int, str]:
    if code is not None and 4000 <= code < 5000:
        return code, reason
    if code == NORMAL:
        return NORMAL, reason
    return GOING_AWAY, reason or localize(t("view.lost"))


def _offline() -> Response:
    return ErrorBody.new("DEVICE_OFFLINE", t("computer.offline")).response(503)


def _silent(channel: Channel) -> Response:
    return ErrorBody.new("DEVICE_ERROR", channel.close_reason or t("computer.silent")).response(502)


def _refused(status: int, answer: Any) -> Response:
    error = answer.get("error") if isinstance(answer, dict) else None
    said = error if isinstance(error, dict) else {}
    message = heard(said, "message") or t("computer.noReason")
    details = {"kind": str(said["kind"])} if said.get("kind") else {}
    return ErrorBody.new("DEVICE_REFUSED", message, details).response(status)


def _bearer(ws: WebSocket) -> str | None:
    scheme, _, value = ws.headers.get("authorization", "").partition(" ")
    return value.strip() if scheme.lower() == "bearer" and value.strip() else None
