from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from typing import Any
from uuid import UUID, uuid4

import pytest
from atlas_agent.bots import news as news_module
from atlas_agent.bots.news import Expected, RunNews
from atlas_agent.redisx import get_redis_component
from atlas_agent.stream.relay import EventRelay
from atlas_base import utcnow
from atlas_engine.contracts.events import EventType, TraceEvent

THREAD, RUN, KEY = uuid4(), uuid4(), uuid4()


class Desk:
    def __init__(self) -> None:
        self.relay = EventRelay(get_redis_component().events)
        self.woken: list[UUID] = []
        self.news = RunNews(EventRelay(get_redis_component().event_streams), self._wake)

    async def _wake(self, key: UUID) -> None:
        self.woken.append(key)

    async def says(self, kind: EventType, run: UUID = RUN, depth: int = 0) -> None:
        data = {"text": "好", "block": 0} if kind is EventType.MESSAGE_DELTA else {}
        event = TraceEvent(seq=1, run_id=run, ts=utcnow(), type=kind, depth=depth, data=data)
        await self.relay.publish(event, thread_id=THREAD)

    async def expect(self, text_in_s: float | None = 0.0, within_s: float = 1.0) -> None:
        since = await self.relay.tip(THREAD)
        self.news.expect(KEY, Expected(THREAD, RUN, since, text_in_s), within_s=within_s)

    async def woken_in(self, seconds: float) -> bool:
        try:
            async with asyncio.timeout(seconds):
                while not self.woken:
                    await asyncio.sleep(0.01)
        except TimeoutError:
            return False
        return True


@pytest.fixture
async def desk(monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[Desk]:
    monkeypatch.setattr(news_module, "_SETTLE_S", 0.02)
    monkeypatch.setattr(news_module, "_SLACK_S", 0.0)
    desk = Desk()
    yield desk
    await desk.news.stop()


@pytest.mark.parametrize(
    "kind",
    [
        EventType.RUN_FINISHED,
        EventType.RUN_FAILED,
        EventType.RUN_CANCELLED,
        EventType.RUN_SUSPENDED,
    ],
)
async def test_ends_do_not_wait_for_the_interval(desk: Desk, kind: EventType) -> None:
    await desk.expect(text_in_s=30, within_s=30)
    await desk.says(kind)
    assert await desk.woken_in(1)
    assert desk.woken == [KEY]


async def test_text_waits_for_the_interval(desk: Desk) -> None:
    await desk.expect(text_in_s=0.4, within_s=5)
    await desk.says(EventType.MESSAGE_DELTA)
    assert not await desk.woken_in(0.2)
    assert await desk.woken_in(1)


async def test_what_was_already_there_is_not_news(desk: Desk) -> None:
    await desk.says(EventType.MESSAGE_DELTA)
    await desk.expect(within_s=0.2)
    assert not await desk.woken_in(0.4)


async def test_what_came_before_it_started_waiting_counts(desk: Desk) -> None:
    since = await desk.relay.tip(THREAD)
    await desk.says(EventType.RUN_FINISHED)
    desk.news.expect(KEY, Expected(THREAD, RUN, since, None), within_s=5)
    assert await desk.woken_in(1)


@pytest.mark.parametrize(
    ("said", "text_in_s"),
    [
        ({"kind": EventType.THINKING_DELTA}, 0.0),
        ({"kind": EventType.APPROVAL_REQUIRED}, 0.0),
        ({"kind": EventType.MESSAGE_DELTA, "depth": 1}, 0.0),
        ({"kind": EventType.RUN_FINISHED, "run": uuid4()}, 0.0),
        ({"kind": EventType.MESSAGE_DELTA}, None),
    ],
)
async def test_the_rest_does_not_wake(
    desk: Desk, said: dict[str, Any], text_in_s: float | None
) -> None:
    await desk.expect(text_in_s, within_s=0.3)
    await desk.says(**said)
    assert not await desk.woken_in(0.5)


async def test_a_newer_wait_replaces_the_older(desk: Desk) -> None:
    await desk.expect(within_s=5)
    await desk.expect(within_s=5)
    await desk.says(EventType.RUN_FINISHED)
    assert await desk.woken_in(1)
    await asyncio.sleep(0.1)
    assert desk.woken == [KEY]


async def test_too_many_fall_back_to_the_regular_look(
    desk: Desk, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(news_module, "BOT_NEWS_CONNECTIONS", 0)
    await desk.expect(within_s=5)
    await desk.says(EventType.RUN_FINISHED)
    assert not await desk.woken_in(0.2)


async def test_broken_redis_is_left_to_the_regular_look(
    desk: Desk, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def broken(*_: Any, **__: Any) -> Any:
        raise ConnectionError("断了")

    monkeypatch.setattr(EventRelay, "wait_after", broken)
    await desk.expect(within_s=5)
    assert not await desk.woken_in(0.2)


async def test_nothing_is_awaited_after_stopping(desk: Desk) -> None:
    await desk.expect(within_s=5)
    await desk.news.stop()
    await desk.expect(within_s=5)
    await desk.says(EventType.RUN_FINISHED)
    assert not await desk.woken_in(0.2)
