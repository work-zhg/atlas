from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any

from atlas_engine.contracts import ModelUnavailable
from atlas_engine.contracts.events import EventType, Thinking
from atlas_engine.contracts.model import Usage
from atlas_engine.contracts.spec import LimitSpec
from atlas_engine.kernel.loop import End
from harness import Rig, Say, Script, asks, call, reader


def notes(rig: Rig) -> str:
    return str([entry.content for entry in rig.journal.entries if entry.kind.value == "notice"])


def spends(*steps: Say, tokens: int, **about: Any) -> Rig:
    rig = Rig(Script(*steps), **about)
    rig.spec["limits"] = LimitSpec(max_total_tokens=tokens)
    return rig


def look(id_: str, used: Usage) -> Say:
    return replace(asks(call(id_, "look", n=int(id_[1:]))), usage=used)


async def test_too_many_tokens_stops_before_asking_again() -> None:
    rig = spends(look("c1", Usage(900, 200)), Say("好"), tokens=1_000, tools=[reader()])
    await rig.run()
    assert rig.last.data["error_kind"] == "limit_exceeded"
    assert len(rig.model.requests) == 1 and rig.outcomes() == {"c1": "done"}


async def test_an_answer_already_given_is_not_lost_to_the_limit() -> None:
    rig = await spends(Say("好", usage=Usage(5_000, 200)), tokens=1_000).run()
    assert rig.end is End.FINISHED


async def test_what_came_from_the_cache_does_not_count() -> None:
    cached = Usage(10, 10, cache_read=90_000)
    steps = [look("c1", cached), look("c2", cached), Say("好", usage=cached)]
    rig = await spends(*steps, tokens=1_000, tools=[reader()]).run()
    assert rig.end is End.FINISHED and "快到上限" not in notes(rig)
    assert rig.of(EventType.USAGE_UPDATED)[0]["input_tokens"] == 3 * 90_010


async def test_it_is_told_once_to_wrap_up_when_tokens_run_low() -> None:
    steps = [look("c1", Usage(850, 0)), look("c2", Usage(50, 0)), Say("好", usage=Usage(1, 1))]
    rig = await spends(*steps, tokens=1_000, tools=[reader()]).run()
    assert rig.end is End.FINISHED and notes(rig).count("快到上限") == 1
    assert "已用 850/1000 tokens" in notes(rig)


async def test_tokens_spent_before_a_wait_count_too() -> None:
    question = {
        "question": "哪个？",
        "header": "选",
        "options": [{"label": "甲", "description": ""}, {"label": "乙", "description": ""}],
    }
    asked = replace(asks(call("q", "ask_user_question", questions=[question])), usage=Usage(1_100))
    rig = await spends(asked, Say("好"), tokens=1_000).run()
    assert rig.end is End.SUSPENDED
    rig.decide("q", status="approved")
    await rig.run()
    assert rig.last.data["error_kind"] == "limit_exceeded" and len(rig.model.requests) == 1


async def test_one_success_forgives_earlier_failures() -> None:
    def answer(args: dict[str, Any]) -> Any:
        return "好" if args["n"] == 2 else RuntimeError("坏了")

    steps = [asks(call(f"c{n}", "look", n=n)) for n in range(6)]
    rig = await Rig(Script(*steps, Say("好")), tools=[reader(answer=answer)]).run()
    given = rig.outcomes()
    assert [given[f"c{n}"] for n in range(5)] == ["failed", "failed", "done", "failed", "failed"]
    assert "停用" not in str(rig.results())


async def test_a_failed_run_still_reports_what_it_used() -> None:
    down = ModelUnavailable("模型现在用不了")
    rig = await Rig(Script(asks(call("a", "look")), down), tools=[reader()]).run()
    *_, used, failed = rig.events
    assert used.type is EventType.USAGE_UPDATED and used.data["steps"] == 1
    assert failed.type is EventType.RUN_FAILED
    assert (failed.data["error_kind"], failed.data["retryable"]) == ("model_unavailable", True)


async def test_every_step_thinks_in_its_own_block_closed_before_the_tool() -> None:
    first = replace(asks(call("a", "look")), thinking="先查")
    rig = await Rig(Script(first, Say("好", thinking="查到了")), tools=[reader()]).run()
    kinds = [event.type for event in rig.events]
    closed = [n for n, kind in enumerate(kinds) if kind is EventType.THINKING_COMPLETED]
    assert [rig.events[n].data["block"] for n in closed] == [0, 1]
    assert closed[0] < kinds.index(EventType.TOOL_STARTED)
    assert closed[1] < kinds.index(EventType.MESSAGE_DELTA)
    assert all("查" not in data["text"] for data in rig.of(EventType.MESSAGE_DELTA))


def test_thinking_is_sent_in_batches_but_the_first_words_at_once() -> None:
    now = datetime(2027, 1, 1, tzinfo=UTC)
    thinking = Thinking()
    sent = [thinking.add("想", now + timedelta(milliseconds=n)) for n in range(20)]
    assert sent[0] and not any(sent[1:])
    later = thinking.add("想", now + timedelta(milliseconds=80))
    assert later[0][1]["text"] == "想" * 20
    [(kind, done)] = thinking.seal(now + timedelta(seconds=1))
    assert kind is EventType.THINKING_COMPLETED and done["duration_ms"] == 1_000
