from __future__ import annotations

import asyncio
import time
from datetime import UTC, datetime

import pytest
from atlas_base import (
    InvalidCursor,
    RequestContext,
    background,
    current_context,
    current_locale,
    decode_cursor,
    encode_cursor,
    entering,
    match_locale,
    new_request_id,
    outbound_headers,
    parse_request_id,
    utcnow,
    uuid7,
)


def test_uuid7_is_ordered_by_time():
    first = uuid7()
    time.sleep(0.002)
    second = uuid7()
    assert first.version == second.version == 7
    assert first < second


def test_utcnow_is_aware():
    assert utcnow().utcoffset().total_seconds() == 0


def test_request_id_format():
    rid = new_request_id()
    assert parse_request_id(rid) == rid
    assert parse_request_id(rid.upper()) == rid
    for bad in (None, "", "r-1234", rid + "0", "x" * 32, rid[:-1] + "\n", "a" * 5000):
        assert parse_request_id(bad) is None


def test_outbound_headers_follow_the_context():
    assert outbound_headers() == {}
    with entering(RequestContext("a" * 32)):
        assert outbound_headers() == {"X-Request-Id": "a" * 32, "Accept-Language": "zh-CN"}
    assert current_context() is None


def test_background_gets_its_own_id_and_remembers_the_cause():
    with entering(RequestContext("a" * 32)), background("job:sweep") as ctx:
        assert ctx.request_id != "a" * 32
        assert (ctx.caused_by, ctx.task) == ("a" * 32, "job:sweep")
    with background("queue", caused_by="b" * 32) as ctx:
        assert ctx.caused_by == "b" * 32


async def test_contexts_do_not_leak_between_tasks():
    seen: dict[str, str] = {}

    async def one(name: str) -> None:
        with entering(RequestContext(name * 32)):
            await asyncio.sleep(0.001)
            ctx = current_context()
            assert ctx is not None
            seen[name] = ctx.request_id

    await asyncio.gather(*(one(c) for c in "abc"))
    assert seen == {c: c * 32 for c in "abc"}


def test_a_cursor_comes_back_as_it_went_in() -> None:
    at, last = datetime(2026, 12, 24, 9, 30, 0, 123456, tzinfo=UTC), uuid7()
    assert decode_cursor(encode_cursor(at, last)) == (at, last)


@pytest.mark.parametrize("bad", ["", "不是游标", "abc", encode_cursor(utcnow(), uuid7())[:-6]])
def test_a_broken_cursor_is_rejected(bad: str) -> None:
    with pytest.raises(InvalidCursor):
        decode_cursor(bad)


def test_the_request_language_goes_along_with_outgoing_calls() -> None:
    assert current_locale() == "zh-CN"
    with entering(RequestContext("a" * 32, locale="en-US")):
        assert outbound_headers()["Accept-Language"] == "en-US"
        with background("job:sweep"):
            assert current_locale() == "en-US"
        with background("job:notify", locale="zh-CN"):
            assert current_locale() == "zh-CN"


@pytest.mark.parametrize(
    ("header", "expected"),
    [
        ("en-US", "en-US"),
        ("en-GB,zh;q=0.5", "en-US"),
        ("fr-FR,fr;q=0.9,zh-TW;q=0.4,en;q=0.2", "zh-CN"),
        ("zh-CN;q=0.1, en;q=0.9", "en-US"),
        ("fr", None),
        ("en;q=0", None),
        ("en;q=oops", None),
        ("*", None),
        ("", None),
        (None, None),
    ],
)
def test_the_best_supported_language_is_picked(header: str | None, expected: str | None) -> None:
    assert match_locale(header) == expected
