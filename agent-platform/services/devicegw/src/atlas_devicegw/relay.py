"""会话与文件转发（c4-model/agent/devicegw/code-devicegw-relay.html）。

    HostRelay      给 Agent 服务一个和 bridge 用法一样的会话地址：
                   取登记 → 找设备的连接 → 开会话流 → 对转
    FileRelay      读本机文件的请求变成文件流：首帧是响应头，之后是内容块
    BrowserRelay   本机浏览器的固定请求（开、关接管窗口，剪贴板，状态）：开一路浏览器通道，一问一答
    ViewRelay      看本机浏览器的画面：开一路画面流，和 Agent 服务的 WebSocket 原样对转
    Pipe           两边对转帧，不解析内容
    ClosePolicy    关闭原因对照，只写这一处
    LaunchResolver 把登记里的启动参数变成连接器能直接用的（补上网关地址和会话令牌）

★ 只转发、不解析会话流：序号、确认、补发、审批都由 Agent 服务和 bridge 两端处理。画面流也一样：
  里面是 VNC 的原始字节，不解析、不落盘、不进日志。
★ 设备不在本实例就关闭并说「可以重连」：Agent 服务重连前会重新查在线表，连到设备现在所在的实例；
  网关实例之间不转发。
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass
from typing import Any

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
#: 会话已结束、被取代、本机拒绝：原样告诉 Agent 服务，它不再重连
SESSION_GONE = 4410
SUPERSEDED = 4409
DEVICE_REJECTED = 4403
#: 读文件时等首帧（响应头）的时限
FILE_HEAD_TIMEOUT_S = 30.0
#: 浏览器请求等答复的时限：开接管窗口时浏览器可能还没起来，要等连接器拉起（几十秒）
BROWSER_TIMEOUT_S = 120.0


class ClosePolicy:
    """关闭原因对照。设备那边断了、设备不在本实例、网关停机都说「可以重连」。"""

    PASS_THROUGH = frozenset({NORMAL, SESSION_GONE, SUPERSEDED, DEVICE_REJECTED})

    @classmethod
    def to_server(cls, code: int | None, reason: str) -> tuple[int, str]:
        if code in cls.PASS_THROUGH:
            assert code is not None
            return code, reason
        return GOING_AWAY, reason or "和设备的连接断了"


class LaunchResolver:
    def __init__(self, registry: SessionRegistry) -> None:
        self._registry = registry

    def resolve(self, binding: SessionBinding) -> dict[str, Any]:
        """登记里的启动参数 → 开会话流时交给连接器的头。模型接入补上网关地址和会话令牌。"""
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
            await ws.close(INTERNAL_ERROR, "会话没有登记")
            return
        link = self._links.local(binding.device)
        if link is None:
            await ws.close(GOING_AWAY, "设备不在本实例")
            return
        try:
            channel = await link.open_channel(SESSION, self._resolver.resolve(binding))
        except ConnectionError:
            await ws.close(GOING_AWAY, "和设备的连接断了")
            return
        await Pipe().run(ws, channel)


class Pipe:
    """两边各一个任务对转，不解析内容；任何一端结束就按关闭原因对照关另一端。

    ★ 断开不取消对端正在做的事：一轮在电脑上照常进行。
    """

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
            # Agent 服务那边关了：断开不取消电脑上正在做的事，这一轮照常进行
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
    """文件流的首帧，语义和 HTTP 响应头一样。"""

    status: int
    headers: dict[str, str]
    #: 列改动、列目录的结果；不成功时是原因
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
    """读本机文件：每个请求一条文件流。op：changes / list / roots / fetch。"""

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
        if head.status not in (200, 206):  # 304：没变
            return Response(status_code=head.status, headers=head.headers)
        return StreamingResponse(_chunks(channel), status_code=head.status, headers=head.headers)


async def _chunks(channel: Channel) -> AsyncIterator[bytes]:
    try:
        async for item in channel:
            yield item.encode() if isinstance(item, str) else item
    finally:
        await channel.close()


class BrowserRelay:
    """本机浏览器的固定请求：开、关接管窗口，剪贴板，状态。每个请求一路浏览器通道，首帧就是答复
    {"status": …, "body": …}。连接器按本机策略核对，拒绝的原因原样回来（403 + message）。"""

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
            message = f"电脑上的浏览器 {int(BROWSER_TIMEOUT_S)} 秒内没有回答"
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
    """看本机浏览器的画面：Agent 服务（已核对是本人）连这里，在设备的控制连接里开一路画面流。

    ★ 开流头只带会话和对话（屏幕按对话分块），没有地址和端口：连接器自己找本机的画面服务。
    ★ 连接器拒绝或画面服务断了的关闭码（4403 本机不允许、4404 这个对话还没用过浏览器……）原样
      交给 Agent 服务，它再告诉网页。
    """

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
            await ws.close(GOING_AWAY, "电脑不在线")
            return
        try:
            channel = await link.open_channel(VIEW, {"thread": thread, "screen": screen})
        except ConnectionError:
            await ws.close(GOING_AWAY, "和电脑的连接断了")
            return
        await Pipe(_view_close).run(ws, channel)


def _view_close(code: int | None, reason: str) -> tuple[int, str]:
    """画面流的关闭原因：连接器给的 4xxx 原样交回，其余都是「画面断了」。"""
    if code is not None and 4000 <= code < 5000:
        return code, reason
    if code == NORMAL:
        return NORMAL, reason
    return GOING_AWAY, reason or "画面断了"


def _offline() -> Response:
    return ErrorBody.new("DEVICE_OFFLINE", "电脑不在线").response(503)


def _silent(channel: Channel) -> Response:
    """没有答复，通道就关了。"""
    return ErrorBody.new("DEVICE_ERROR", channel.close_reason or "电脑没有回答").response(502)


def _refused(status: int, answer: Any) -> Response:
    """连接器回的错误，写成平台的统一格式。

    ★ 连接器自己的写法是 {"error": {"kind", "message"}}：它装在用户的电脑上，版本不跟着平台走，
      所以在这里翻译，Agent 服务只认一种格式。
    """
    error = answer.get("error") if isinstance(answer, dict) else None
    said = error if isinstance(error, dict) else {}
    message = str(said.get("message") or "电脑没有说明原因")
    details = {"kind": str(said["kind"])} if said.get("kind") else {}
    return ErrorBody.new("DEVICE_REFUSED", message, details).response(status)


def _bearer(ws: WebSocket) -> str | None:
    scheme, _, value = ws.headers.get("authorization", "").partition(" ")
    return value.strip() if scheme.lower() == "bearer" and value.strip() else None
