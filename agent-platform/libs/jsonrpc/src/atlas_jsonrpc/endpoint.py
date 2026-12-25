from __future__ import annotations

import asyncio
import contextvars
import itertools
import logging
from collections.abc import Awaitable, Callable
from typing import Any

from .channel import MessageChannel
from .errors import ChannelClosed, ErrorCode, RpcFault
from .frames import InvalidFrame, Notification, Request, RequestId, Response, encode, parse_frame

__all__ = ["NotificationHandler", "RequestHandler", "RpcEndpoint", "current_request_id"]

logger = logging.getLogger(__name__)

RequestHandler = Callable[[str, Any], Awaitable[Any]]
NotificationHandler = Callable[[str, Any], Awaitable[None]]

_current_request_id: contextvars.ContextVar[RequestId | None] = contextvars.ContextVar(
    "atlas_jsonrpc_request_id", default=None
)


def current_request_id() -> RequestId | None:
    return _current_request_id.get()


class RpcEndpoint:
    def __init__(
        self,
        channel: MessageChannel,
        *,
        name: str,
        on_request: RequestHandler | None = None,
        on_notification: NotificationHandler | None = None,
    ) -> None:
        self._channel = channel
        self._name = name
        self._on_request = on_request
        self._on_notification = on_notification
        self._ids = itertools.count(1)
        self._pending: dict[RequestId, asyncio.Future[Any]] = {}
        self._handlers: set[asyncio.Task[None]] = set()
        self._send_lock = asyncio.Lock()
        self._closed = asyncio.Event()

    @property
    def closed(self) -> bool:
        return self._closed.is_set()

    async def wait_closed(self) -> None:
        await self._closed.wait()

    async def request(self, method: str, params: Any, *, timeout: float | None) -> Any:
        future = await self.start_request(method, params)
        return await asyncio.wait_for(future, timeout)

    async def start_request(self, method: str, params: Any) -> asyncio.Future[Any]:
        if self.closed:
            raise ChannelClosed(f"{self._name}：通道已关闭")
        request_id = next(self._ids)
        future: asyncio.Future[Any] = asyncio.get_running_loop().create_future()
        self._pending[request_id] = future
        future.add_done_callback(lambda _done: self._pending.pop(request_id, None))
        try:
            await self._send(encode(Request(request_id, method, params)))
        except BaseException:
            future.cancel()
            raise
        return future

    async def notify(self, method: str, params: Any) -> None:
        await self._send(encode(Notification(method, params)))

    async def _send(self, text: str) -> None:
        if self.closed:
            raise ChannelClosed(f"{self._name}：通道已关闭")
        async with self._send_lock:
            await self._channel.send(text)

    async def run(self) -> None:
        try:
            while True:
                text = await self._channel.receive()
                if text is None:
                    break
                await self._dispatch(text)
        finally:
            await self._shutdown()

    async def _dispatch(self, text: str) -> None:
        try:
            frame = parse_frame(text)
        except InvalidFrame as exc:
            logger.warning("%s：收到非法帧：%s", self._name, exc)
            if exc.reply:
                await self._reply(Response(exc.request_id, error=exc.fault))
            return

        match frame:
            case Request():
                task = asyncio.create_task(
                    self._handle_request(frame), name=f"{self._name}:{frame.method}"
                )
                self._handlers.add(task)
                task.add_done_callback(self._handlers.discard)
            case Notification():
                await self._handle_notification(frame)
            case Response():
                self._resolve(frame)

    async def _handle_request(self, request: Request) -> None:
        if self._on_request is None:
            fault = RpcFault(ErrorCode.METHOD_NOT_FOUND, f"不支持的方法：{request.method}")
            await self._reply(Response(request.id, error=fault))
            return
        _current_request_id.set(request.id)
        try:
            result = await self._on_request(request.method, request.params)
        except RpcFault as fault:
            response = Response(request.id, error=fault)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("%s：处理请求 %s 时出错", self._name, request.method)
            response = Response(request.id, error=RpcFault(ErrorCode.INTERNAL_ERROR, "内部错误"))
        else:
            response = Response(request.id, result=result)
        await self._reply(response)

    async def _handle_notification(self, notification: Notification) -> None:
        if self._on_notification is None:
            return
        try:
            await self._on_notification(notification.method, notification.params)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("%s：处理通知 %s 时出错", self._name, notification.method)

    def _resolve(self, response: Response) -> None:
        future = self._pending.get(response.id) if response.id is not None else None
        if future is None or future.done():
            logger.warning("%s：收到无人等待的响应 id=%r", self._name, response.id)
            return
        if response.error is not None:
            future.set_exception(response.error)
        else:
            future.set_result(response.result)

    async def _reply(self, response: Response) -> None:
        try:
            await self._send(encode(response))
        except ChannelClosed:
            logger.debug("%s：通道已关闭，丢弃对 id=%r 的回复", self._name, response.id)

    async def _shutdown(self) -> None:
        self._closed.set()
        for future in list(self._pending.values()):
            if not future.done():
                future.set_exception(ChannelClosed(f"{self._name}：通道已关闭"))
        self._pending.clear()
        handlers = list(self._handlers)
        for task in handlers:
            task.cancel()
        await asyncio.gather(*handlers, return_exceptions=True)
