"""跨副本通知：进程内版本和 Redis 版本跑同一组用例（两份 NoticeBus = 两个副本）。"""

from __future__ import annotations

import asyncio
import json
import logging
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from typing import Any

import pytest
import redis.asyncio as aioredis
from atlas_redis import (
    CatchUpReason,
    LocalBroker,
    LocalTransport,
    Notice,
    NoticeBus,
    NoticeKind,
    NoticeScope,
    PubSubHub,
    RedisConfig,
    RedisRuntime,
    Signal,
)

REDIS_URL = "redis://unit-test.invalid:6379/15"
TENANT, OTHER = uuid.uuid4(), uuid.uuid4()


def notice(
    kind: NoticeKind = NoticeKind.INVALIDATE,
    scope: NoticeScope = NoticeScope.TENANT,
    fallback_s: float = 30.0,
) -> Notice:
    # 名字带随机数：发布订阅不分库，别的进程的消息不会混进来
    return Notice(
        "noticetest", f"n-{uuid.uuid4().hex[:8]}", kind, scope, "东西", fallback_s=fallback_s
    )


class Replica:
    """一个副本：一份 NoticeBus，外加怎么让它断线。"""

    def __init__(self, bus: NoticeBus, drop: Callable[[], Awaitable[None]]) -> None:
        self.bus = bus
        #: 订阅连接断一下、再自己连上
        self.drop = drop


class Seen:
    """记下收到的和补过的。"""

    def __init__(self) -> None:
        self.signals: list[Signal] = []
        self.catch_ups: list[CatchUpReason] = []

    async def handle(self, signal: Signal) -> None:
        self.signals.append(signal)

    async def catch_up(self, reason: CatchUpReason) -> None:
        self.catch_ups.append(reason)


async def until(ok: Callable[[], bool], timeout: float = 5.0) -> None:
    async with asyncio.timeout(timeout):
        while not ok():
            await asyncio.sleep(0.01)


class _Line:
    """一个副本的订阅连接。drop 之后，这条连接下一次读就断；再建的是好的。"""

    def __init__(self, raw: aioredis.Redis) -> None:
        self._raw = raw
        self._live: list[asyncio.Event] = []

    def pubsub(self) -> Any:
        ps = self._raw.pubsub()
        read, cut = ps.get_message, asyncio.Event()

        async def get_message(**kw: Any) -> Any:
            if cut.is_set():
                raise aioredis.ConnectionError("Connection closed by server.")
            return await read(**kw)

        ps.get_message = get_message
        self._live.append(cut)
        return ps

    async def drop(self) -> None:
        assert self._live
        for cut in self._live:
            cut.set()
        self._live.clear()


@pytest.fixture(params=["local", "redis"])
async def replicas(request: pytest.FixtureRequest) -> AsyncIterator[tuple[Replica, Replica]]:
    if request.param == "local":
        broker = LocalBroker()

        def local() -> Replica:
            transport = LocalTransport(broker)

            async def drop() -> None:
                transport.disconnect()
                transport.reconnect()

            return Replica(NoticeBus(transport), drop)

        a, b = local(), local()
        yield a, b
        await a.bus.stop()
        await b.bus.stop()
        return

    runtimes, out = [], []
    for _ in range(2):
        raw = aioredis.from_url(REDIS_URL, socket_timeout=None)
        line = _Line(raw)
        rt = RedisRuntime(
            RedisConfig(url=REDIS_URL, service="noticetest", pubsub_backoff_min_s=0.05),
            _pubsub_factory=line.pubsub,
        )

        runtimes.append((rt, raw))
        out.append(Replica(rt.notices, line.drop))
    yield out[0], out[1]
    for rt, raw in runtimes:
        await rt.aclose()
        await raw.aclose()


async def test_other_replica_and_self_both_receive(replicas: tuple[Replica, Replica]) -> None:
    a, b = replicas
    n = notice()
    seen_a, seen_b = Seen(), Seen()
    a.bus.on(n, seen_a.handle, catch_up=seen_a.catch_up)
    b.bus.on(n, seen_b.handle, catch_up=seen_b.catch_up)
    a.bus.start()
    b.bus.start()
    # 刚订阅好也补一次：启动到订阅好之间可能漏了
    await until(lambda: bool(seen_a.catch_ups and seen_b.catch_ups))
    assert seen_b.catch_ups == [CatchUpReason.SUBSCRIBED]

    thing = uuid.uuid4()
    assert await a.bus.publish(n, [thing, thing], tenant=TENANT)
    await until(lambda: bool(seen_a.signals and seen_b.signals))
    assert seen_b.signals == [Signal(n, (str(thing),), TENANT)]
    assert seen_b.signals[0].uuids == (thing,)
    assert not seen_b.signals[0].everything

    await a.bus.publish(n, tenant=TENANT)
    await until(lambda: len(seen_b.signals) == 2)
    assert seen_b.signals[1].everything
    assert a.bus.stats()[n.name]["published"] == 2
    assert b.bus.stats()[n.name]["received"] == 2


async def test_catches_up_after_the_connection_drops(replicas: tuple[Replica, Replica]) -> None:
    a, b = replicas
    n, w = notice(), notice(NoticeKind.WAKE)
    seen = Seen()
    b.bus.on(n, seen.handle, catch_up=seen.catch_up)
    b.bus.start()
    await until(lambda: seen.catch_ups == [CatchUpReason.SUBSCRIBED])
    async with b.bus.watch(w, "x", tenant=TENANT) as watch:
        await watch.wait(2)  # 新频道订阅好时叫一次

        await b.drop()
        await until(lambda: CatchUpReason.RECONNECTED in seen.catch_ups)
        # 在等的人也被叫醒，回库再看一眼
        assert await watch.wait(2)

    await a.bus.publish(n, ["after"], tenant=TENANT)
    await until(lambda: bool(seen.signals))
    assert b.bus.stats()[n.name]["catch_ups"] == {"subscribed": 1, "reconnected": 1}


async def test_wait_for_wakes_only_the_one_who_waits(replicas: tuple[Replica, Replica]) -> None:
    a, b = replicas
    n = notice(NoticeKind.WAKE)
    db: dict[tuple[uuid.UUID, str], str] = {}
    looks: dict[tuple[uuid.UUID, str], int] = {}

    async def waiting(tenant: uuid.UUID, subject: str) -> str | None:
        async def check() -> str | None:
            looks[tenant, subject] = looks.get((tenant, subject), 0) + 1
            return db.get((tenant, subject))

        return await b.bus.wait_for(n, subject, check, tenant=tenant, timeout_s=10)

    mine = asyncio.create_task(waiting(TENANT, "one"))
    # 编号一样、企业不一样：不该被叫醒
    others = asyncio.create_task(waiting(OTHER, "one"))
    # 查一次库 + 频道订阅好时再查一次
    await until(lambda: looks.get((TENANT, "one"), 0) == 2 and looks.get((OTHER, "one"), 0) == 2)

    db[TENANT, "one"] = "approved"
    await a.bus.publish(n, ["one"], tenant=TENANT)
    assert await asyncio.wait_for(mine, 2) == "approved"
    assert looks[OTHER, "one"] == 2

    db[OTHER, "one"] = "rejected"
    # 不带编号 = 这个企业的全部
    await a.bus.publish(n, tenant=OTHER)
    assert await asyncio.wait_for(others, 2) == "rejected"


async def test_wait_for_looks_by_itself_when_the_signal_is_lost(
    replicas: tuple[Replica, Replica],
) -> None:
    _, b = replicas
    n = notice(NoticeKind.WAKE, fallback_s=0.2)
    answers = iter([None, None, None, "done"])

    async def check() -> str | None:
        return next(answers, "done")

    assert await b.bus.wait_for(n, "x", check, tenant=TENANT, timeout_s=5) == "done"

    async def never() -> None:
        return None

    assert await b.bus.wait_for(n, "x", never, tenant=TENANT, timeout_s=0.3) is None


async def test_backlog_turns_into_one_catch_up() -> None:
    bus = NoticeBus(LocalTransport(), queue_maxsize=3)
    n = notice()
    gate, busy, seen = asyncio.Event(), asyncio.Event(), Seen()

    async def slow(signal: Signal) -> None:
        busy.set()
        await gate.wait()
        await seen.handle(signal)

    bus.on(n, slow, catch_up=seen.catch_up)
    bus.start()
    await until(lambda: bool(seen.catch_ups))
    await bus.publish(n, ["0"], tenant=TENANT)
    await busy.wait()
    for i in range(1, 20):
        await bus.publish(n, [str(i)], tenant=TENANT)
    await until(lambda: bus.stats()[n.name]["received"] == 20)
    gate.set()
    await until(lambda: CatchUpReason.BACKLOG in seen.catch_ups)
    await asyncio.sleep(0.05)
    # 正在处理的那一条做完，剩下的 19 条并成一次「补一次」
    assert [s.ids for s in seen.signals] == [("0",)]
    assert seen.catch_ups == [CatchUpReason.SUBSCRIBED, CatchUpReason.BACKLOG]
    # 补完以后照常一条条来
    await bus.publish(n, ["later"], tenant=TENANT)
    await until(lambda: len(seen.signals) == 2)
    await bus.stop()


async def test_one_handler_failing_or_stuck_does_not_affect_others() -> None:
    bus = NoticeBus(LocalTransport())
    n = notice()
    good = Seen()

    async def bad(signal: Signal) -> None:
        raise RuntimeError("boom")

    async def bad_catch_up(reason: CatchUpReason) -> None:
        raise RuntimeError("boom")

    async def stuck(signal: Signal) -> None:
        await asyncio.Event().wait()

    bus.on(n, bad, catch_up=bad_catch_up)
    bus.on(n, stuck, catch_up=good.catch_up)
    bus.on(n, good.handle, catch_up=good.catch_up)
    bus.start()
    await until(lambda: len(good.catch_ups) == 2)
    for i in range(3):
        await bus.publish(n, [str(i)], tenant=TENANT)
    await until(lambda: len(good.signals) == 3)
    assert bus.stats()[n.name]["handler_errors"] == 4  # 三条 + 刚订阅好那次补
    await bus.stop()


async def test_big_batches_are_split_and_bad_messages_are_skipped() -> None:
    broker = LocalBroker()
    transport = LocalTransport(broker)
    bus = NoticeBus(transport)
    n, seen = notice(), Seen()
    bus.on(n, seen.handle, catch_up=seen.catch_up)
    bus.start()
    await until(lambda: bool(seen.catch_ups))
    await transport.publish(n.channel, "not json")
    await transport.publish(n.channel, json.dumps({"ids": ["x"]}))
    await bus.publish(n, [str(i) for i in range(450)], tenant=TENANT)
    await until(lambda: len(seen.signals) == 3)
    assert [len(s.ids) for s in seen.signals] == [200, 200, 50]
    assert bus.stats()[n.name]["handler_errors"] == 2
    await bus.stop()


async def test_registration_rules() -> None:
    bus = NoticeBus(LocalTransport())
    with pytest.raises(ValueError, match="兜底"):
        notice(fallback_s=0)
    n = notice()
    with pytest.raises(ValueError, match="企业编号"):
        await bus.publish(n, ["x"])
    with pytest.raises(ValueError, match="企业编号"):
        await bus.publish(notice(scope=NoticeScope.PLATFORM), ["x"], tenant=TENANT)
    with pytest.raises(ValueError, match="失效类"):
        async with bus.watch(n, "x", tenant=TENANT):
            pass
    twin = Notice(n.system, n.name, n.kind, n.scope, n.subject, fallback_s=1)
    with pytest.raises(ValueError, match="两份"):
        bus.on(twin, Seen().handle, catch_up=Seen().catch_up)


async def test_publish_failure_is_counted_and_soon_drains_on_stop() -> None:
    class Down(LocalTransport):
        async def publish(self, channel: str, payload: str) -> bool:
            await asyncio.sleep(0.05)
            return False

    bus = NoticeBus(Down())
    n, seen = notice(), Seen()
    bus.on(n, seen.handle, catch_up=seen.catch_up)
    bus.start()
    await until(lambda: bool(seen.catch_ups))
    # 发不出去：别的副本等兜底，自己照样马上处理
    assert not await bus.publish(n, ["x"], tenant=TENANT)
    await until(lambda: [s.ids for s in seen.signals] == [("x",)])
    bus.publish_soon(n, ["y"], tenant=TENANT)
    await bus.stop()
    assert bus.stats()[n.name]["publish_failed"] == 2


class _DeadConn:
    """连得上、订阅得了，之后再也没有回音（半开的连接）。"""

    def __init__(self) -> None:
        self.pings = 0
        self.confirms: list[dict[str, Any]] = []

    async def subscribe(self, *channels: str) -> None:
        self.confirms = [{"type": "subscribe", "channel": c, "data": 1} for c in channels]

    async def ping(self) -> None:
        self.pings += 1

    async def get_message(
        self, *, ignore_subscribe_messages: bool, timeout: float
    ) -> dict[str, Any] | None:
        if self.confirms:
            return self.confirms.pop()
        await asyncio.sleep(0.005)
        return None

    async def aclose(self) -> None:
        pass


async def test_half_open_connection_is_noticed_and_long_outage_alerts(
    caplog: pytest.LogCaptureFixture,
) -> None:
    conns: list[_DeadConn] = []

    def connect() -> _DeadConn:
        if conns:
            raise ConnectionError("refused")
        conns.append(_DeadConn())
        return conns[-1]

    rt = RedisRuntime(RedisConfig(url=REDIS_URL, service="noticetest"))
    hub = PubSubHub(
        commands=rt.commands,
        pubsub_factory=connect,
        backoff_min_s=0.01,
        backoff_max_s=0.02,
        heartbeat_s=0.03,
    )
    bus = NoticeBus(hub)
    n, seen = notice(fallback_s=0.1), Seen()
    bus.on(n, seen.handle, catch_up=seen.catch_up)
    with caplog.at_level(logging.WARNING):
        bus.start()
        await until(lambda: conns != [] and hub.connected)
        await until(lambda: not hub.connected)  # 三次心跳没回音，当断了
        await until(lambda: any("超过兜底" in r.getMessage() for r in caplog.records))
        await asyncio.sleep(0.1)
    assert conns[0].pings >= 2
    # 一次断线只告警一次
    assert sum("超过兜底" in r.getMessage() for r in caplog.records) == 1
    await bus.stop()
    await rt.aclose()
