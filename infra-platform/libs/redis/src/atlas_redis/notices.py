from __future__ import annotations

import asyncio
import contextlib
import json
import logging
from collections import defaultdict, deque
from collections.abc import AsyncIterator, Awaitable, Callable, Iterable
from dataclasses import asdict, dataclass, field
from enum import StrEnum
from functools import partial
from typing import Any
from uuid import UUID

from .keyspace import KeySpace
from .pubsub import Sink, Transport

__all__ = [
    "CatchUpReason",
    "LocalBroker",
    "LocalTransport",
    "Notice",
    "NoticeBus",
    "NoticeKind",
    "NoticeScope",
    "Signal",
    "Watch",
]

logger = logging.getLogger(__name__)

_IDS_PER_MESSAGE = 200
_DRAIN_S = 2.0


class NoticeKind(StrEnum):
    INVALIDATE = "invalidate"
    WAKE = "wake"


class NoticeScope(StrEnum):
    PLATFORM = "platform"
    TENANT = "tenant"


class CatchUpReason(StrEnum):
    SUBSCRIBED = "subscribed"
    RECONNECTED = "reconnected"
    BACKLOG = "backlog"


@dataclass(frozen=True, slots=True)
class Notice:
    system: str
    name: str
    kind: NoticeKind
    scope: NoticeScope
    subject: str
    fallback_s: float

    def __post_init__(self) -> None:
        if self.fallback_s <= 0:
            raise ValueError(f"通知 {self.name} 必须有兜底时间")

    @property
    def channel(self) -> str:
        return KeySpace(service=self.system, domain="notice").key(self.name)


@dataclass(frozen=True, slots=True)
class Signal:
    notice: Notice
    ids: tuple[str, ...]
    tenant: UUID | None = None

    @property
    def everything(self) -> bool:
        return not self.ids

    @property
    def uuids(self) -> tuple[UUID, ...]:
        return tuple(UUID(i) for i in self.ids)


Handler = Callable[[Signal], Awaitable[None]]
CatchUp = Callable[[CatchUpReason], Awaitable[None]]


@dataclass
class _Stats:
    published: int = 0
    publish_failed: int = 0
    received: int = 0
    handler_errors: int = 0
    catch_ups: dict[str, int] = field(default_factory=dict)


class _Registration:
    def __init__(
        self, notice: Notice, handle: Handler, catch_up: CatchUp, stats: _Stats, maxsize: int
    ) -> None:
        self._notice = notice
        self._handle = handle
        self._catch_up = catch_up
        self._stats = stats
        self._maxsize = maxsize
        self._queue: deque[Signal] = deque()
        self._due: CatchUpReason | None = None
        self._ready = asyncio.Event()
        self._working = False
        self._task: asyncio.Task[None] | None = None

    @property
    def busy(self) -> bool:
        return self._working or self._due is not None or bool(self._queue)

    def start(self) -> None:
        if self._task is None:
            self._task = asyncio.create_task(self._run(), name=f"notice:{self._notice.channel}")

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None

    def offer(self, signal: Signal) -> None:
        if self._due is not None:
            return
        if len(self._queue) >= self._maxsize:
            logger.warning(
                "通知 %s 处理不过来，积压 %d 条：改成补一次", self._notice.name, len(self._queue)
            )
            self.catch_up(CatchUpReason.BACKLOG)
            return
        self._queue.append(signal)
        self._ready.set()

    def catch_up(self, reason: CatchUpReason) -> None:
        self._queue.clear()
        self._due = reason
        self._stats.catch_ups[reason] = self._stats.catch_ups.get(reason, 0) + 1
        self._ready.set()

    async def _run(self) -> None:
        while True:
            await self._ready.wait()
            self._ready.clear()
            while self._due is not None or self._queue:
                self._working = True
                try:
                    if self._due is not None:
                        reason, self._due = self._due, None
                        await self._catch_up(reason)
                    else:
                        await self._handle(self._queue.popleft())
                except Exception:
                    self._stats.handler_errors += 1
                    logger.exception("通知 %s 处理出错", self._notice.name)
                finally:
                    self._working = False


class Watch:
    def __init__(self, notice: Notice) -> None:
        self._notice = notice
        self._event = asyncio.Event()

    def notify(self) -> None:
        self._event.set()

    async def wait(self, timeout_s: float | None = None) -> bool:
        limit = self._notice.fallback_s
        if timeout_s is not None:
            limit = min(limit, timeout_s)
        try:
            async with asyncio.timeout(limit):
                await self._event.wait()
        except TimeoutError:
            return False
        self._event.clear()
        return True


class NoticeBus:
    def __init__(self, transport: Transport, *, queue_maxsize: int = 256) -> None:
        self._transport = transport
        self._maxsize = queue_maxsize
        self._notices: dict[str, Notice] = {}
        self._stats: dict[str, _Stats] = defaultdict(_Stats)
        self._registrations: dict[str, list[_Registration]] = defaultdict(list)
        self._watches: dict[tuple[str, UUID | None, str], set[Watch]] = defaultdict(set)
        self._subscribed: set[str] = set()
        self._alerted: set[str] = set()
        self._sending: set[asyncio.Task[bool]] = set()
        self._started = False
        transport.attach(_Inbox(self))

    def start(self) -> None:
        if self._started:
            return
        self._started = True
        for registrations in self._registrations.values():
            for registration in registrations:
                registration.start()
        self._transport.start()

    async def stop(self) -> None:
        self._started = False
        if self._sending:
            await asyncio.wait(self._sending, timeout=_DRAIN_S)
        await self._transport.stop()
        for registrations in self._registrations.values():
            for registration in registrations:
                await registration.stop()

    async def settle(self) -> None:
        while True:
            if self._sending:
                await asyncio.wait(self._sending)
            await asyncio.sleep(0)
            if not self._sending and not any(
                r.busy for registrations in self._registrations.values() for r in registrations
            ):
                return

    async def publish(
        self, notice: Notice, ids: Iterable[UUID | str] = (), *, tenant: UUID | None = None
    ) -> bool:
        self._check(notice, tenant)
        stats = self._stats[notice.channel]
        unique = list(dict.fromkeys(str(i) for i in ids))
        chunks = [
            unique[i : i + _IDS_PER_MESSAGE] for i in range(0, len(unique), _IDS_PER_MESSAGE)
        ] or [[]]
        ok = True
        # 逐个：一条消息放不下的编号分几条发
        for chunk in chunks:
            payload = json.dumps(
                {"tenant": str(tenant) if tenant else None, "ids": chunk}, separators=(",", ":")
            )
            if await self._transport.publish(notice.channel, payload):
                stats.published += 1
            else:
                stats.publish_failed += 1
                ok = False
                if self._listening(notice.channel):
                    self._received(notice.channel, payload)
        return ok

    def publish_soon(
        self, notice: Notice, ids: Iterable[UUID | str] = (), *, tenant: UUID | None = None
    ) -> None:
        self._check(notice, tenant)
        task = asyncio.get_running_loop().create_task(
            self.publish(notice, tuple(ids), tenant=tenant)
        )
        self._sending.add(task)
        task.add_done_callback(self._sending.discard)

    def on(self, notice: Notice, handle: Handler, *, catch_up: CatchUp) -> None:
        self._listen(notice)
        registration = _Registration(
            notice, handle, catch_up, self._stats[notice.channel], self._maxsize
        )
        self._registrations[notice.channel].append(registration)
        if self._started:
            registration.start()

    @contextlib.asynccontextmanager
    async def watch(
        self, notice: Notice, subject: UUID | str, *, tenant: UUID | None = None
    ) -> AsyncIterator[Watch]:
        self._check(notice, tenant)
        if notice.kind is not NoticeKind.WAKE:
            raise ValueError(f"通知 {notice.name} 是失效类的，不能等")
        self._listen(notice)
        self.start()
        key = (notice.channel, tenant, str(subject))
        watch = Watch(notice)
        self._watches[key].add(watch)
        try:
            yield watch
        finally:
            self._watches[key].discard(watch)
            if not self._watches[key]:
                del self._watches[key]

    async def wait_for[T](
        self,
        notice: Notice,
        subject: UUID | str,
        check: Callable[[], Awaitable[T | None]],
        *,
        tenant: UUID | None = None,
        timeout_s: float | None = None,
    ) -> T | None:
        loop = asyncio.get_running_loop()
        deadline = None if timeout_s is None else loop.time() + timeout_s
        async with self.watch(notice, subject, tenant=tenant) as watch:
            while True:
                found = await check()
                if found is not None:
                    return found
                left = None if deadline is None else deadline - loop.time()
                if left is not None and left <= 0:
                    return None
                await watch.wait(left)

    def stats(self) -> dict[str, dict[str, Any]]:
        return {self._notices[ch].name: asdict(s) for ch, s in self._stats.items()}

    def _check(self, notice: Notice, tenant: UUID | None) -> None:
        known = self._notices.setdefault(notice.channel, notice)
        if known != notice:
            raise ValueError(f"通知 {notice.name} 登记了两份不一样的")
        if (tenant is not None) != (notice.scope is NoticeScope.TENANT):
            raise ValueError(
                f"通知 {notice.name} 的范围是 {notice.scope}，企业编号给得不对：{tenant}"
            )

    def _listen(self, notice: Notice) -> None:
        known = self._notices.setdefault(notice.channel, notice)
        if known != notice:
            raise ValueError(f"通知 {notice.name} 登记了两份不一样的")
        self._transport.listen(notice.channel)

    def _listening(self, channel: str) -> bool:
        return channel in self._registrations or any(ch == channel for ch, _, _ in self._watches)

    def _received(self, channel: str, payload: str) -> None:
        notice = self._notices[channel]
        stats = self._stats[channel]
        stats.received += 1
        try:
            data = json.loads(payload)
            tenant = data["tenant"]
            signal = Signal(
                notice, tuple(str(i) for i in data["ids"]), UUID(tenant) if tenant else None
            )
        except (ValueError, KeyError, TypeError):
            stats.handler_errors += 1
            logger.warning("通知 %s 的消息看不懂：%.200s", notice.name, payload)
            return
        for registration in self._registrations.get(channel, ()):
            registration.offer(signal)
        if signal.everything:
            self._wake(channel, signal.tenant)
        for subject in signal.ids:
            for watch in self._watches.get((channel, signal.tenant, subject), ()):
                watch.notify()

    def _wake(self, channel: str, tenant: UUID | None = None) -> None:
        for (ch, owner, _), watches in self._watches.items():
            if ch == channel and (tenant is None or owner == tenant):
                for watch in watches:
                    watch.notify()

    def _ready(self, channel: str) -> None:
        reason = (
            CatchUpReason.RECONNECTED if channel in self._subscribed else CatchUpReason.SUBSCRIBED
        )
        self._subscribed.add(channel)
        self._alerted.discard(channel)
        for registration in self._registrations.get(channel, ()):
            registration.catch_up(reason)
        self._wake(channel)

    def _down(self, down_s: float) -> None:
        for channel in {*self._registrations, *(ch for ch, _, _ in self._watches)}:
            notice = self._notices[channel]
            if down_s > notice.fallback_s and channel not in self._alerted:
                self._alerted.add(channel)
                logger.error(
                    "通知 %s 的订阅断了 %.0f 秒，超过兜底 %.0f 秒：这段时间别的副本的改动全靠兜底",
                    notice.name,
                    down_s,
                    notice.fallback_s,
                )


class _Inbox(Sink):
    def __init__(self, bus: NoticeBus) -> None:
        self._bus = bus

    def on_message(self, channel: str, payload: str) -> None:
        self._bus._received(channel, payload)

    def on_subscribed(self, channel: str) -> None:
        self._bus._ready(channel)

    def on_down(self, down_s: float) -> None:
        self._bus._down(down_s)


class LocalBroker:
    def __init__(self) -> None:
        self.transports: list[LocalTransport] = []


class LocalTransport:
    def __init__(self, broker: LocalBroker | None = None) -> None:
        self._broker = broker or LocalBroker()
        self._broker.transports.append(self)
        self._sink: Sink | None = None
        self._channels: set[str] = set()
        self._connected = False

    def attach(self, sink: Sink) -> None:
        self._sink = sink

    def listen(self, channel: str) -> None:
        if channel not in self._channels:
            self._channels.add(channel)
            if self._connected:
                self._soon(partial(_subscribed, channel))

    async def publish(self, channel: str, payload: str) -> bool:
        for transport in self._broker.transports:
            if transport._connected and channel in transport._channels:
                transport._soon(lambda sink: sink.on_message(channel, payload))
        return True

    def start(self) -> None:
        if not self._connected:
            self.reconnect()

    async def stop(self) -> None:
        self._connected = False

    def stats(self) -> dict[str, Any]:
        return {"connected": self._connected, "channels": len(self._channels)}

    def disconnect(self) -> None:
        self._connected = False

    def reconnect(self) -> None:
        self._connected = True
        for channel in sorted(self._channels):
            self._soon(partial(_subscribed, channel))

    def _soon(self, deliver: Callable[[Sink], None]) -> None:
        if self._sink is not None:
            asyncio.get_running_loop().call_soon(deliver, self._sink)


def _subscribed(channel: str, sink: Sink) -> None:
    sink.on_subscribed(channel)
