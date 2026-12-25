from __future__ import annotations

from uuid import uuid4

import pytest
from atlas_agent.redisx import make_redis
from atlas_agent.settings import get_settings
from atlas_agent.stream.relay import EventRelay, thread_seq_key


@pytest.fixture
async def relay():
    redis = make_redis(get_settings())
    try:
        yield EventRelay(redis), redis
    finally:
        await redis.aclose()


async def test_sequence_is_monotonic(relay) -> None:
    r, redis = relay
    thread_id = uuid4()
    try:
        got = [await r.next_thread_seq(thread_id, floor=0) for _ in range(5)]
        assert got == [1, 2, 3, 4, 5]
    finally:
        await redis.delete(thread_seq_key(thread_id))


async def test_floor_is_only_used_when_the_key_is_missing(relay) -> None:
    r, redis = relay
    thread_id = uuid4()
    try:
        assert await r.next_thread_seq(thread_id, floor=100) == 101
        assert await r.next_thread_seq(thread_id, floor=0) == 102
    finally:
        await redis.delete(thread_seq_key(thread_id))


async def test_recovery_continues_from_the_db_watermark(relay) -> None:
    r, redis = relay
    thread_id = uuid4()
    try:
        assert await r.next_thread_seq(thread_id, floor=0) == 1
        assert await r.next_thread_seq(thread_id, floor=0) == 2

        await redis.delete(thread_seq_key(thread_id))

        assert await r.next_thread_seq(thread_id, floor=2) == 3, (
            "序号从 1 重来了 —— 前端会把后续事件全部当成重复丢掉"
        )
    finally:
        await redis.delete(thread_seq_key(thread_id))


async def test_concurrent_allocation_never_collides(relay) -> None:
    import asyncio

    r, redis = relay
    thread_id = uuid4()
    try:
        got = await asyncio.gather(*[r.next_thread_seq(thread_id, floor=0) for _ in range(50)])
        assert sorted(got) == list(range(1, 51)), f"撞号或有空洞：{sorted(got)}"
    finally:
        await redis.delete(thread_seq_key(thread_id))


async def test_the_key_carries_a_long_ttl(relay) -> None:
    r, redis = relay
    thread_id = uuid4()
    try:
        await r.next_thread_seq(thread_id, floor=0)
        ttl = await redis.ttl(thread_seq_key(thread_id))
        assert ttl > 86_400, f"序号 key 的 TTL 太短：{ttl}s"
    finally:
        await redis.delete(thread_seq_key(thread_id))
