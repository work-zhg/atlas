from __future__ import annotations

import asyncio
import contextlib
import itertools
import logging
from collections.abc import Awaitable, Callable
from enum import IntEnum
from typing import Any, Protocol

from .frames import Close, Credit, Data, FrameError, Open, decode, encode

__all__ = [
    "Channel",
    "ChannelClosed",
    "ChannelStalled",
    "Mux",
    "Priority",
    "SendScheduler",
    "Transport",
]

logger = logging.getLogger(__name__)

NORMAL = 1000
GOING_AWAY = 1001
INTERNAL_ERROR = 1011
PROTOCOL_VIOLATION = 4400


class Transport(Protocol):
    async def send(self, message: str | bytes) -> None: ...

    async def receive(self) -> str | bytes | None: ...

    async def close(self, code: int = NORMAL, reason: str = "") -> None: ...


class Priority(IntEnum):
    CONTROL = 0
    SESSION = 1
    VIEW = 2
    FILE = 3


KIND_PRIORITY = {
    "browser": Priority.CONTROL,
    "session": Priority.SESSION,
    "view": Priority.VIEW,
    "file": Priority.FILE,
}


class ChannelClosed(Exception):
    def __init__(self, code: int, reason: str = "") -> None:
        super().__init__(f"通道已关闭（{code} {reason}）")
        self.code = code
        self.reason = reason


class ChannelStalled(ChannelClosed):
    pass


OnOpen = Callable[["Channel"], Awaitable[None]]


class Channel:
    def __init__(
        self,
        mux: Mux,
        ch: int,
        kind: str,
        head: dict[str, Any],
        *,
        window: int,
        stall_s: float,
    ) -> None:
        self._mux = mux
        self.id = ch
        self.kind = kind
        self.head = head
        self._window = window
        self._stall_s = stall_s
        self._credit = window
        self._credit_changed = asyncio.Event()
        self._inbox: asyncio.Queue[str | bytes | None] = asyncio.Queue()
        self._unacked = 0
        self.closed = False
        self.close_code: int | None = None
        self.close_reason = ""

    @property
    def priority(self) -> Priority:
        return KIND_PRIORITY.get(self.kind, Priority.FILE)

    async def send(self, payload: str | bytes) -> None:
        if self.closed:
            raise ChannelClosed(self.close_code or NORMAL, self.close_reason)
        loop = asyncio.get_running_loop()
        deadline = loop.time() + self._stall_s
        while self._credit <= 0:
            self._credit_changed.clear()
            remaining = deadline - loop.time()
            if remaining <= 0:
                await self.close(INTERNAL_ERROR, "对端长时间不读，这一路被关闭")
                raise ChannelStalled(INTERNAL_ERROR, "stalled")
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._credit_changed.wait(), remaining)
            if self.closed:
                raise ChannelClosed(self.close_code or NORMAL, self.close_reason)
        self._credit -= _size(payload)
        await self._mux._send(encode(Data(self.id, payload)), self.priority)

    async def receive(self) -> str | bytes | None:
        item = await self._inbox.get()
        if item is None:
            self._inbox.put_nowait(None)
            return None
        self._unacked += _size(item)
        if self._unacked >= self._window // 2 and not self.closed:
            n, self._unacked = self._unacked, 0
            with contextlib.suppress(ConnectionError):
                await self._mux._send(encode(Credit(self.id, n)), Priority.CONTROL)
        return item

    def __aiter__(self) -> Channel:
        return self

    async def __anext__(self) -> str | bytes:
        item = await self.receive()
        if item is None:
            raise StopAsyncIteration
        return item

    async def close(self, code: int = NORMAL, reason: str = "") -> None:
        if self.closed:
            return
        self._mark_closed(code, reason)
        with contextlib.suppress(ConnectionError):
            await self._mux._send(encode(Close(self.id, code, reason)), Priority.CONTROL)

    def _mark_closed(self, code: int, reason: str) -> None:
        self.closed = True
        self.close_code, self.close_reason = code, reason
        self._mux._forget(self.id)
        self._inbox.put_nowait(None)
        self._credit_changed.set()

    def _deliver(self, payload: str | bytes) -> None:
        if not self.closed:
            self._inbox.put_nowait(payload)

    def _grant(self, n: int) -> None:
        self._credit += n
        self._credit_changed.set()


class SendScheduler:
    def __init__(self) -> None:
        self._queue: asyncio.PriorityQueue[tuple[int, int, str | bytes, asyncio.Future[None]]] = (
            asyncio.PriorityQueue()
        )
        self._seq = itertools.count()

    def put(self, message: str | bytes, priority: Priority) -> asyncio.Future[None]:
        sent: asyncio.Future[None] = asyncio.get_running_loop().create_future()
        self._queue.put_nowait((int(priority), next(self._seq), message, sent))
        return sent

    async def next(self) -> tuple[str | bytes, asyncio.Future[None]]:
        _, _, message, sent = await self._queue.get()
        return message, sent

    def fail_all(self, message: str) -> None:
        while not self._queue.empty():
            *_, sent = self._queue.get_nowait()
            if not sent.done():
                sent.set_exception(ConnectionError(message))


class Mux:
    def __init__(
        self,
        transport: Transport,
        *,
        opener: bool,
        on_open: OnOpen | None = None,
        window: int = 1 << 20,
        stall_s: float = 30.0,
    ) -> None:
        self._transport = transport
        self._on_open = on_open
        self._window = window
        self._stall_s = stall_s
        self._ids = itertools.count(1 if opener else 2, 2)
        self._channels: dict[int, Channel] = {}
        self._outgoing = SendScheduler()
        self._tasks: set[asyncio.Task[Any]] = set()
        self._done = asyncio.Event()
        self.lost_code = GOING_AWAY
        self.lost_reason = "连接断开"

    @property
    def channels(self) -> dict[int, Channel]:
        return dict(self._channels)

    @property
    def done(self) -> bool:
        return self._done.is_set()

    async def open(self, kind: str, head: dict[str, Any] | None = None) -> Channel:
        if self._done.is_set():
            raise ConnectionError("连接已断开")
        ch = next(self._ids)
        channel = self._channel(ch, kind, head or {})
        await self._send(encode(Open(ch, kind, channel.head)), Priority.CONTROL)
        return channel

    async def run(self) -> None:
        sender = asyncio.create_task(self._send_loop())
        try:
            await self._read_loop()
        finally:
            self._done.set()
            sender.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await sender
            self._outgoing.fail_all("连接已断开")
            for channel in list(self._channels.values()):
                channel._mark_closed(self.lost_code, self.lost_reason)
            for task in list(self._tasks):
                task.cancel()

    async def close(self, code: int = NORMAL, reason: str = "") -> None:
        self.lost_code, self.lost_reason = code, reason
        with contextlib.suppress(Exception):
            await self._transport.close(code, reason)

    def _channel(self, ch: int, kind: str, head: dict[str, Any]) -> Channel:
        channel = Channel(self, ch, kind, head, window=self._window, stall_s=self._stall_s)
        self._channels[ch] = channel
        return channel

    def _forget(self, ch: int) -> None:
        self._channels.pop(ch, None)

    async def _send(self, message: str | bytes, priority: Priority) -> None:
        if self._done.is_set():
            raise ConnectionError("连接已断开")
        await self._outgoing.put(message, priority)

    async def _send_loop(self) -> None:
        while True:
            message, future = await self._outgoing.next()
            try:
                await self._transport.send(message)
            except Exception as exc:
                if not future.done():
                    future.set_exception(ConnectionError(str(exc)))
                continue
            if not future.done():
                future.set_result(None)

    async def _read_loop(self) -> None:
        while True:
            try:
                message = await self._transport.receive()
            except Exception:
                logger.info("控制连接读失败", exc_info=True)
                return
            if message is None:
                return
            try:
                frame = decode(message)
            except FrameError as exc:
                logger.warning("对端发来不合格式的帧：%s", exc)
                await self.close(PROTOCOL_VIOLATION, str(exc))
                return
            match frame:
                case Data(ch=ch, payload=payload):
                    if (channel := self._channels.get(ch)) is not None:
                        channel._deliver(payload)
                case Credit(ch=ch, n=n):
                    if (channel := self._channels.get(ch)) is not None:
                        channel._grant(n)
                case Close(ch=ch, code=code, reason=reason):
                    if (channel := self._channels.get(ch)) is not None:
                        channel._mark_closed(code, reason)
                case Open(ch=ch, kind=kind, head=head):
                    if ch in self._channels:
                        continue
                    channel = self._channel(ch, kind, head)
                    if self._on_open is None:
                        await channel.close(PROTOCOL_VIOLATION, "这一端不接受开通道")
                        continue
                    self._spawn(self._on_open(channel))

    def _spawn(self, coro: Awaitable[None]) -> None:
        async def guarded() -> None:
            try:
                await coro
            except Exception:
                logger.exception("处理通道时出错")

        task = asyncio.create_task(guarded())
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)


def _size(payload: str | bytes) -> int:
    return len(payload.encode()) if isinstance(payload, str) else len(payload)
