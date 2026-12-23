"""验证 atlas_agent 接入 atlas_redis：EventRelay 快跳 / EVALSHA，跨副本通知。"""

from __future__ import annotations

import asyncio
import re
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, urlunsplit
from uuid import UUID, uuid4

from atlas_agent import redisx
from atlas_agent.caching import MISS
from atlas_agent.config import get_settings
from atlas_agent.notices import SERVICE_MODEL_CHANGED
from atlas_agent.redisx import RedisComponent
from atlas_agent.repositories import service_model as service_models
from atlas_agent.stream.relay import (
    EventRelay,
    cancel_key,
    thread_lock_key,
    thread_seq_key,
    thread_stream_key,
)
from atlas_engine.contracts.events import EventType, TraceEvent
from atlas_notices import Notices
from atlas_redis import LocalBroker, RedisClient
from atlas_tenancy import TenantScope


class _FakeRelayRaw:
    def __init__(self) -> None:
        self.entries: list[tuple[str, dict[str, str]]] = []
        self.seq = 0
        self.evalsha_calls = 0
        self.xrevrange_calls = 0
        self.xrange_calls = 0
        self.xread_batches: list[list[Any]] = []

    async def evalsha(self, _sha: str, _numkeys: int, *args: Any) -> int:
        self.evalsha_calls += 1
        floor = int(args[1])
        if self.seq == 0:
            self.seq = floor
        self.seq += 1
        return self.seq

    def pipeline(self, transaction: bool = False) -> _FakePipe:
        return _FakePipe(self)

    async def xrevrange(self, _key: str, *, max: str = "+", min: str = "-", count: int = 1) -> list:
        self.xrevrange_calls += 1
        return [self.entries[-1]] if self.entries else []

    async def xrange(
        self, _key: str, *, min: str = "-", max: str = "+", count: int | None = None
    ) -> list:
        self.xrange_calls += 1
        if min.startswith("("):
            after = min[1:]
            idx = next((i for i, (eid, _) in enumerate(self.entries) if eid == after), -1)
            items = self.entries[idx + 1 :]
        else:
            items = self.entries
        return items[:count] if count is not None else items

    async def xread(self, _streams: dict[str, str], *, count: int = 100, block: int = 1000) -> list:
        if self.xread_batches:
            return self.xread_batches.pop(0)
        return []


class _FakePipe:
    def __init__(self, raw: _FakeRelayRaw) -> None:
        self._raw = raw

    async def __aenter__(self) -> _FakePipe:
        return self

    async def __aexit__(self, *_exc: object) -> None:
        return None

    def xadd(self, _key: str, fields: dict[str, Any], **_kw: Any) -> _FakePipe:
        eid = f"{len(self._raw.entries) + 1}-0"
        self._raw.entries.append((eid, {k: str(v) for k, v in fields.items()}))
        return self

    def expire(self, _key: str, _ttl: int) -> _FakePipe:
        return self

    async def execute(self) -> list[Any]:
        return [True, True]


def _make_event(run_id: Any, seq: int) -> TraceEvent:
    return TraceEvent(
        seq=seq,
        thread_seq=0,
        run_id=run_id,
        ts=datetime.now(UTC),
        type=EventType.MESSAGE_DELTA,
        depth=0,
        data={"delta": f"tok-{seq}", "block": 0},
    )


async def test_event_relay_uses_evalsha_fast_skip_and_skips_corrupt_entries() -> None:
    raw = _FakeRelayRaw()
    client = RedisClient(raw, service="agent")
    relay = EventRelay(client)
    thread_id = uuid4()
    run_id = uuid4()

    for i in range(1, 4):
        stamped = await relay.publish(_make_event(run_id, i), thread_id=thread_id, floor=0)
        assert stamped.thread_seq == i
    assert raw.evalsha_calls == 3

    # 1) 末尾快跳：after_seq=3 时只查 1 次 XREVRANGE，0 次 XRANGE
    ev4 = _make_event(run_id, 4).stamped(4)
    raw.xread_batches = [
        [
            (
                "stream",
                [("4-0", {"thread_seq": "4", "payload": ev4.model_dump_json()})],
            )
        ]
    ]
    got = []
    async for ev in relay.tail_thread(thread_id, after_seq=3, block_ms=10):
        if ev is not None:
            got.append(ev)
            break
    assert [e.thread_seq for e in got] == [4]
    assert raw.xrevrange_calls == 1
    assert raw.xrange_calls == 0

    # 2) 损坏条目容错：插入一条坏 JSON，回放跳过它继续产出后续合法事件
    raw.entries.insert(1, ("1-5", {"thread_seq": "2", "payload": "{not-valid-json"}))
    raw.xread_batches = []
    replayed = []
    async for ev in relay.tail_thread(thread_id, after_seq=1, block_ms=10):
        if ev is None:
            break
        replayed.append(ev.thread_seq)
    assert replayed == [2, 3]


async def _until(ok: Callable[[], bool]) -> None:
    async with asyncio.timeout(2):
        while not ok():
            await asyncio.sleep(0.005)


async def test_each_purpose_can_live_on_its_own_instance() -> None:
    """REDIS_EVENTS_URL、REDIS_NOTICES_URL 各配各的：事件只写进事件那一份，别的一条不沾。"""
    base = get_settings()
    events_url, notices_url = (_other_db(base.redis_url, n) for n in (14, 12))
    split = base.model_copy(
        update={"redis_events_url": events_url, "redis_notices_url": notices_url}
    )
    component = RedisComponent(split)
    thread_id, run_id = uuid4(), uuid4()
    keys = [
        thread_stream_key(thread_id),
        thread_seq_key(thread_id),
        thread_lock_key(thread_id),
        cancel_key(run_id),
    ]
    try:
        relay = EventRelay(component.events)
        await relay.publish(_make_event(run_id, 1), thread_id=thread_id)
        assert await relay.acquire_thread_lock(thread_id, owner=run_id, ttl_s=60)
        await relay.request_cancel(run_id)
        # 阻塞读走的是同一个实例
        tail = EventRelay(component.event_streams).tail_thread(thread_id, after_seq=0, block_ms=50)
        first = await anext(tail)
        assert first is not None and first.run_id == run_id
        assert await component.events.exists(*keys) == 4
        assert await component.commands.exists(*keys) == 0

        got = asyncio.Event()

        async def changed(_: Any) -> None:
            got.set()

        component.notices.on(SERVICE_MODEL_CHANGED, changed)
        component.notices.start()
        plain = RedisComponent(base)  # 还连着旧实例的副本：收不到，所以要一起切
        try:
            await asyncio.sleep(0.3)
            got.clear()
            with TenantScope.enter(uuid4()):
                await plain.notices.send(SERVICE_MODEL_CHANGED, "title")
                await asyncio.sleep(0.3)
                assert not got.is_set()
                await component.notices.send(SERVICE_MODEL_CHANGED, "title")
            await asyncio.wait_for(got.wait(), 5)
        finally:
            await plain.aclose()
    finally:
        await component.events.delete(*keys)
        await component.aclose()


async def test_purposes_share_one_pool_when_not_split() -> None:
    component = RedisComponent(get_settings().model_copy(update={"redis_events_url": ""}))
    try:
        assert component.events is component.commands
        assert component.event_streams is component.runtime.blocking
    finally:
        await component.aclose()


def test_only_the_event_relay_gets_the_events_instance() -> None:
    """事件那一份只用来建 EventRelay；建 EventRelay 也只用那一份（RunService 的由 deps 传入）。"""
    root = Path(redisx.__file__).parent
    misuse = []
    for path in root.rglob("*.py"):
        if path.name in ("redisx.py", "relay.py"):
            continue
        text = path.read_text(encoding="utf-8")
        misuse += [
            f"{path.relative_to(root)}: {arg}"
            for arg in re.findall(r"EventRelay\(([\w.]+(?:\(\))?)", text)
            if arg not in ("shared_events_redis()", "redis", "streams")
        ]
        if "shared_events_redis()" in text.replace("EventRelay(shared_events_redis()", ""):
            misuse.append(f"{path.relative_to(root)}: 直接用了事件那一份")
        if "EventRelay(redis" in text and path.name != "run.py":
            misuse.append(f"{path.relative_to(root)}: EventRelay(redis)")
    assert misuse == []


def _other_db(url: str, db: int) -> str:
    return urlunsplit(urlsplit(url)._replace(path=f"/{db}"))


async def test_service_model_change_on_another_replica_takes_effect_here() -> None:
    """改了系统功能的模型：别的副本只清那个企业、那一项；漏了（断线）就全清。"""
    broker = LocalBroker()
    here, other = Notices.local(broker), Notices.local(broker)
    service_models.follow_changes(here)
    here.start()
    other.start()
    cache = service_models._cache
    mine, theirs = uuid4(), uuid4()

    def cached(tenant: UUID, purpose: str) -> bool:
        return cache.get((tenant, purpose)) is not MISS

    try:
        await asyncio.sleep(0.02)  # 刚订阅好时清一次
        for tenant in (mine, theirs):
            for purpose in ("title", "approval_judge"):
                cache.put((tenant, purpose), None, 60)
        with TenantScope.enter(mine):
            await other.send(SERVICE_MODEL_CHANGED, "title")
        await _until(lambda: not cached(mine, "title"))
        assert cached(mine, "approval_judge") and cached(theirs, "title")

        transport = broker.transports[0]
        transport.disconnect()
        with TenantScope.enter(mine):
            await other.send(SERVICE_MODEL_CHANGED, "approval_judge")
        await asyncio.sleep(0.02)
        assert cached(mine, "approval_judge")  # 断着，没收到
        transport.reconnect()
        await _until(lambda: not cached(mine, "approval_judge") and not cached(theirs, "title"))
    finally:
        await here.stop()
        await other.stop()
        service_models.reset_service_model_cache()
