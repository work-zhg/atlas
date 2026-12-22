"""Redis 发布订阅的连接（c4-model/infra-platform/code-redis.html）：跨副本通知走的那一条。

★ 一个进程只开 **1 条** 专用订阅连接，所有通知共用：每个等待各开一条的话，几百个在等审批的会话
  就会长期占住几百条连接，把平时读写用的池挤满。
★ 只管连接：收到的消息原样交给上面（Sink），队列、补一次、等待都在 notices.py。
★ 「订阅好了」以服务器的确认为准（SUBSCRIBE 的回执），不是以「我们发过订阅命令」为准：
    · 第一次订阅、我们自己重连、redis-py 在里面悄悄重连，都会收到回执 —— 三种情况都能补一次；
    · 回执之前的消息可能漏了，回执之后的（只要连接没断）不会漏。
★ 半开的连接（对面没了、这边不知道）靠心跳认出来：订阅连接上每 heartbeat_s 发一次 PING，
  连着三次没有任何回音就当断了重连。
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from collections.abc import Callable
from typing import Any, Protocol

from .client import RedisClient
from .middleware import FAIL_OPEN_FALLBACK

__all__ = ["PubSubHub", "Sink", "Transport"]

logger = logging.getLogger(__name__)

#: 读一条消息最多等多久；也是新登记的频道最晚多久会去订阅
_POLL_S = 1.0


class Sink(Protocol):
    """收的一方。三个方法都在订阅循环里直接调，不许阻塞、不许抛。"""

    def on_message(self, channel: str, payload: str) -> None: ...

    def on_subscribed(self, channel: str) -> None:
        """这个频道（重新）订阅好了：在这之前的消息可能漏了。"""

    def on_down(self, down_s: float) -> None:
        """还没连上，已经断了这么久。每次重连失败调一次。"""


class Transport(Protocol):
    """通知走的通道：Redis（PubSubHub）或进程内（notices.LocalTransport）。"""

    def attach(self, sink: Sink) -> None: ...

    def listen(self, channel: str) -> None:
        """要收这个频道。重复登记没有影响；开始之前、之后都可以。"""

    async def publish(self, channel: str, payload: str) -> bool:
        """发一条；没发出去返回假，不抛。"""

    def start(self) -> None: ...

    async def stop(self) -> None: ...

    def stats(self) -> dict[str, Any]: ...


class PubSubHub:
    def __init__(
        self,
        *,
        commands: RedisClient,
        pubsub_factory: Callable[[], Any],
        backoff_min_s: float = 0.2,
        backoff_max_s: float = 5.0,
        heartbeat_s: float = 15.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._commands = commands.with_policy(fail_open=True)
        self._pubsub_factory = pubsub_factory
        self._backoff_min_s = backoff_min_s
        self._backoff_max_s = backoff_max_s
        self._heartbeat_s = heartbeat_s
        self._clock = clock

        self._sink: Sink | None = None
        self._wanted: set[str] = set()
        self._has_wanted = asyncio.Event()
        self._confirmed: set[str] = set()
        self._task: asyncio.Task[None] | None = None
        #: 从什么时候起没连上；连着时是 None
        self._down_since: float | None = None
        self._ever_connected = False
        self.reconnect_count = 0

    # ------------------------------------------------------------------ Transport

    def attach(self, sink: Sink) -> None:
        self._sink = sink

    def listen(self, channel: str) -> None:
        self._wanted.add(channel)
        self._has_wanted.set()

    async def publish(self, channel: str, payload: str) -> bool:
        try:
            sent = await self._commands.publish(channel, payload, key_pattern=channel)
        except Exception:
            logger.warning("通知没发出去：channel=%s", channel, exc_info=True)
            return False
        return sent is not FAIL_OPEN_FALLBACK

    def start(self) -> None:
        """开始收（幂等）。没有登记任何频道时不建连接。"""
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._run(), name="atlas-redis-pubsub-hub")

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await self._task
            self._task = None

    @property
    def connected(self) -> bool:
        return bool(self._confirmed)

    def stats(self) -> dict[str, Any]:
        return {
            "connected": self.connected,
            "channels": len(self._wanted),
            "reconnect_count": self.reconnect_count,
            "down_s": round(self._down_s(), 1),
        }

    # ------------------------------------------------------------------ 内部循环

    def _down_s(self) -> float:
        return 0.0 if self._down_since is None else self._clock() - self._down_since

    async def _run(self) -> None:
        backoff = self._backoff_min_s
        self._down_since = self._clock()
        while True:
            await self._has_wanted.wait()
            ps = None
            try:
                ps = self._pubsub_factory()
                await self._read(ps)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                if self._confirmed:  # 连上过才算「断了」；一直连不上的接着上一次算
                    backoff = self._backoff_min_s
                logger.warning("通知的订阅连接断了，%.1fs 后重连：%s", backoff, exc)
            finally:
                self._confirmed.clear()
                if self._down_since is None:
                    self._down_since = self._clock()
                if ps is not None:
                    with contextlib.suppress(Exception):
                        await ps.aclose()
            if self._sink is not None:
                self._sink.on_down(self._down_s())
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2.0, self._backoff_max_s)

    async def _read(self, ps: Any) -> None:
        """一条连接从订阅读到断开；断开以异常的形式出来。"""
        asked: set[str] = set()
        heard = self._clock()
        next_ping = heard + self._heartbeat_s
        while True:
            if missing := self._wanted - asked:
                await ps.subscribe(*sorted(missing))
                asked |= missing
            now = self._clock()
            if now >= next_ping:
                if now - heard > self._heartbeat_s * 3:
                    raise ConnectionError(f"{now - heard:.0f} 秒没有任何回音")
                await ps.ping()
                next_ping = now + self._heartbeat_s
            message = await ps.get_message(ignore_subscribe_messages=False, timeout=_POLL_S)
            if message is None:
                continue
            heard = self._clock()
            kind = message["type"]
            if kind == "message":
                if self._sink is not None:
                    self._sink.on_message(_text(message["channel"]), _text(message["data"]))
            elif kind == "subscribe":
                self._on_confirmed(_text(message["channel"]))

    def _on_confirmed(self, channel: str) -> None:
        if self._down_since is not None:
            if self._ever_connected:
                self.reconnect_count += 1
                logger.info("通知的订阅连接恢复了，断了 %.1fs", self._down_s())
            self._ever_connected = True
            self._down_since = None
        self._confirmed.add(channel)
        if self._sink is not None:
            self._sink.on_subscribed(channel)


def _text(value: Any) -> str:
    return value.decode() if isinstance(value, bytes) else str(value)
