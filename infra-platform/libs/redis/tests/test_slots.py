"""全部副本共用的并发名额：每个用例里两份客户端 = 两个副本，Redis 是进程内的假的。"""

from __future__ import annotations

import asyncio
import math
import uuid
from collections.abc import AsyncIterator

import pytest
from atlas_redis import KeySpace, RedisClient, RedisConfig, RedisRuntime, SharedSlots, SlotsFull
from unit_env import redis_server

REDIS_URL = "redis://unit-test.invalid:6379/15"
KEYS = KeySpace("slottest", "slot")


@pytest.fixture
async def pair() -> AsyncIterator[tuple[RedisClient, RedisClient]]:
    a, b = (RedisRuntime(RedisConfig(url=REDIS_URL, service="slottest")) for _ in range(2))
    yield a.commands, b.commands
    await a.aclose()
    await b.aclose()


@pytest.fixture
def what() -> str:
    return uuid.uuid4().hex


async def test_the_limit_counts_every_replica(
    pair: tuple[RedisClient, RedisClient], what: str
) -> None:
    replicas = [SharedSlots(c, KEYS) for c in pair]
    running = peak = 0

    async def work(i: int) -> None:
        nonlocal running, peak
        async with await replicas[i % 2].acquire(what, limit=3, wait_s=math.inf):
            running += 1
            peak = max(peak, running)
            await asyncio.sleep(0.05)
            running -= 1

    async with asyncio.timeout(20):
        await asyncio.gather(*(work(i) for i in range(12)))
    assert peak == 3


async def test_full_after_waiting_and_free_again_after_release(
    pair: tuple[RedisClient, RedisClient], what: str
) -> None:
    a, b = (SharedSlots(c, KEYS) for c in pair)
    tenant = uuid.uuid4()
    async with await a.acquire(what, limit=1):
        with pytest.raises(SlotsFull):
            await b.acquire(what, limit=1, wait_s=0.3)
        # 别的东西、别的企业各算各的；0 = 不限
        async with (
            await b.acquire(what, "other", limit=1),
            await b.acquire(what, tenant=tenant, limit=1),
            await b.acquire(what, limit=0),
        ):
            pass
    async with await b.acquire(what, limit=1):
        pass


async def test_failure_inside_gives_the_slot_back(
    pair: tuple[RedisClient, RedisClient], what: str
) -> None:
    a, b = (SharedSlots(c, KEYS) for c in pair)
    with pytest.raises(ValueError):
        async with await a.acquire(what, limit=1):
            raise ValueError
    async with await b.acquire(what, limit=1):
        pass


async def test_long_work_keeps_its_slot(pair: tuple[RedisClient, RedisClient], what: str) -> None:
    """★ 租约不是工作时长上限：做得比租约久，名额还在。"""
    a, b = (SharedSlots(c, KEYS) for c in pair)
    async with await a.acquire(what, limit=1, lease_s=0.3):
        with pytest.raises(SlotsFull):
            await b.acquire(what, limit=1, wait_s=1.0)
    async with await b.acquire(what, limit=1):
        pass


async def test_a_crashed_holder_frees_its_slot_after_the_lease(
    pair: tuple[RedisClient, RedisClient], what: str
) -> None:
    a, b = (SharedSlots(c, KEYS) for c in pair)
    await a.acquire(what, limit=1, lease_s=0.3)  # 没有续期、也没有归还：进程崩了
    with pytest.raises(SlotsFull):
        await b.acquire(what, limit=1)
    async with await b.acquire(what, limit=1, wait_s=2.0):
        pass


async def test_cancelled_while_waiting_leaves_nothing_behind(
    pair: tuple[RedisClient, RedisClient], what: str
) -> None:
    a, b = (SharedSlots(c, KEYS) for c in pair)
    async with await a.acquire(what, limit=1):
        waiting = asyncio.create_task(b.acquire(what, limit=1, wait_s=math.inf))
        await asyncio.sleep(0.2)
        waiting.cancel()
        with pytest.raises(asyncio.CancelledError):
            await waiting
    async with await a.acquire(what, limit=1):
        pass


async def test_redis_down_does_not_block_the_work(what: str) -> None:
    redis_server("down.invalid").connected = False
    down = RedisRuntime(RedisConfig(url="redis://down.invalid:6379/0", service="slottest"))
    try:
        slots = SharedSlots(down.commands, KEYS)
        async with asyncio.timeout(10):
            async with await slots.acquire(what, limit=1), await slots.acquire(what, limit=1):
                pass
    finally:
        await down.aclose()
    async with await SharedSlots(None, KEYS).acquire(what, limit=1):  # 没有配 Redis 的部署
        pass
