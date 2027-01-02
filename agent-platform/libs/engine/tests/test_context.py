from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from typing import Any

import pytest
from atlas_engine.contracts import ContextOverflow, ToolEffect
from atlas_engine.contracts.events import EventType
from atlas_engine.contracts.ledger import Entry, EntryKind
from atlas_engine.contracts.model import ModelRequest, StopReason, Usage
from atlas_engine.contracts.spec import CompactionSpec
from atlas_engine.kernel.loop import End
from atlas_engine.kernel.tokens import chars_for, estimate_text
from atlas_engine.runtime import ContextPorts, Summarizer
from harness import TRAITS, MemoryFiles, Rig, Say, Script, asks, call, reader
from test_recovery import when

SMALL = replace(TRAITS, context_window=20_000, max_output=2_000)


class Writer:
    def __init__(self, *summaries: Any) -> None:
        self.summaries = list(summaries)
        self.given: list[Sequence[Entry]] = []

    async def __call__(self, entries: Sequence[Entry], *, focus: str = "") -> str:
        self.given.append(entries)
        summary = self.summaries.pop(0) if self.summaries else "用户要做一件事"
        if isinstance(summary, Exception):
            raise summary
        return str(summary)


def used(tokens: int) -> Usage:
    return Usage(tokens, 50)


def rig_with(*steps: Any, writer: Writer | None = None, **about: Any) -> Rig:
    files = MemoryFiles()
    rig = Rig(Script(*steps, traits=SMALL), files=files, **about)
    rig.caps["context"] = ContextPorts(
        store=files, workspace=files, summarize=writer or Writer(), **rig.caps.get("ports", {})
    )
    return rig


def looks(id_: str, tokens: int = 1_000, **about: Any) -> Say:
    return replace(asks(call(id_, "look", n=int(id_[1:]))), usage=used(tokens), **about)


def sentence(args: dict[str, Any]) -> str:
    return f"第 {args['n']} 条：" + "内容" * 600


async def test_old_results_are_cleared_when_it_gets_crowded() -> None:
    steps = [looks(f"c{n}", 1_000 + n * 1_000) for n in range(9)]
    rig = rig_with(*steps, looks("c9", 11_500), Say("好"), tools=[reader(answer=sentence)])
    await rig.run()
    assert rig.end is End.FINISHED
    (cleared,) = rig.of(EventType.CONTEXT_CLEARED)
    assert cleared["cleared"] >= 4 and not rig.of(EventType.CONTEXT_COMPACTED)
    last = [entry for entry in rig.model.requests[-1].entries if entry.kind is EntryKind.RESULTS]
    assert "已清除" in str(last[0].content) and "已清除" not in str(last[-1].content)
    assert "内容" in str(rig.journal.entries[2].content)


async def test_early_talk_becomes_a_summary() -> None:
    writer = Writer("摘要：查了三条")
    steps = [looks(f"c{n}") for n in range(6)]
    rig = rig_with(*steps, looks("c6", 15_000), Say("好"), writer=writer, tools=[reader()])
    await rig.run()
    assert rig.end is End.FINISHED
    (compacted,) = rig.of(EventType.CONTEXT_COMPACTED)
    assert compacted["summary"] == "摘要：查了三条" and not compacted["degraded"]
    asked = rig.model.requests[-1].entries
    assert asked[0].kind is EntryKind.NOTICE and "摘要：查了三条" in str(asked[0].content)
    assert rig.journal.entries[0].text == "帮我做一件事"
    assert rig.journal.entries[1].kind is EntryKind.REPLY
    originals = [path for path in rig.files.files if path.startswith("/conversation_history")]  # type: ignore[union-attr]
    assert len(originals) == 1 and originals[0] in str(asked[0].content)


async def test_a_summary_survives_a_change_of_machine() -> None:
    writer = Writer("摘要")
    steps = [looks(f"c{n}") for n in range(6)]
    rig = rig_with(*steps, looks("c6", 15_000), Say("好"), writer=writer, tools=[reader()])
    await rig.dies(when(lambda change: change.compacted, "after"))
    await rig.run()
    assert rig.end is End.FINISHED and len(writer.given) == 1


@pytest.mark.parametrize("bad", [[ValueError("x"), ValueError("x")], ["", ""]])
async def test_a_summary_that_cannot_be_written_becomes_a_skeleton(bad: list[Any]) -> None:
    steps = [looks(f"c{n}") for n in range(6)]
    writer = Writer(*bad)
    rig = rig_with(*steps, looks("c6", 15_000), Say("好"), writer=writer, tools=[reader()])
    await rig.run()
    (compacted,) = rig.of(EventType.CONTEXT_COMPACTED)
    assert compacted["degraded"] and "帮我做一件事" in compacted["summary"]
    assert "look：成功" in compacted["summary"]


async def test_a_refusal_for_length_compacts_and_asks_again() -> None:
    steps = [looks(f"c{n}") for n in range(6)]
    rig = rig_with(*steps, ContextOverflow("太长"), Say("好"), tools=[reader()])
    await rig.run()
    assert rig.end is End.FINISHED
    assert rig.of(EventType.CONTEXT_COMPACTED)[0]["reason"] == "overflow"


async def test_still_too_long_after_compacting_names_the_message() -> None:
    writer = Writer()
    long = "这是一段特别长的材料" * 6_000
    rig = rig_with(looks("c0", 15_000), writer=writer, tools=[reader()], says=long)
    rig.caps["context"] = replace(rig.caps["context"], store=None, input_limit_tokens=10**9)
    await rig.run()
    assert rig.last.data["error_kind"] == "context_overflow"


async def test_filling_up_again_and_again_stops_the_run() -> None:
    steps = [looks(f"c{n}") for n in range(6)]
    full = [looks(f"c{n}", 15_000) for n in range(6, 16)]
    rig = rig_with(*steps, *full, tools=[reader()])
    await rig.run()
    assert rig.last.data["error_kind"] == "context_overflow"
    assert len(rig.of(EventType.CONTEXT_COMPACTED)) == 3


async def test_a_very_long_message_is_kept_in_a_file() -> None:
    long = "\n".join(f"第 {n} 行 " + "材料" * 20 for n in range(3_000))
    rig = rig_with(Say("好"), says=long)
    rig.caps["context"] = replace(rig.caps["context"], input_limit_tokens=5_000)
    await rig.run()
    asked = rig.model.requests[0].entries[0]
    assert "全文已保存到" in asked.text and len(asked.text) < 5_000
    assert rig.journal.entries[0].text == long


async def test_files_in_use_come_back_after_compacting() -> None:
    files_then = [asks(call("r0", "read_file", file_path="a.md"))]
    steps = [looks(f"c{n}") for n in range(6)]
    rig = rig_with(*files_then, *steps, looks("c6", 15_000), Say("好"), tools=[reader()])
    assert rig.files is not None
    rig.files.files["/a.md"] = "正在改的文件"
    await rig.run()
    assert rig.of(EventType.CONTEXT_COMPACTED)[0]["restored_files"] == ["a.md"]
    assert "正在改的文件" in str(rig.model.requests[-1].entries[0].content)


def wrote(text: str) -> Say:
    return Say(f"<analysis>想一想</analysis><summary>{text}</summary>")


def talk(count: int, size: int = 50) -> list[Entry]:
    return [
        Entry(EntryKind.USER, [{"type": "text", "text": f"第 {n} 句 " + "话" * size}], seq=n)
        for n in range(1, count + 1)
    ]


async def test_the_summary_is_taken_out_of_its_tags() -> None:
    model = Script(wrote("要点"))
    assert await Summarizer(model)(talk(3), focus="价格") == "要点"
    prompt = model.requests[0].entries[0].text
    assert "第 3 句" in prompt and "价格" in prompt and "网页上写着" in prompt


async def test_a_talk_too_long_for_the_summary_model_is_done_in_parts() -> None:
    def write(request: ModelRequest) -> Say:
        text = request.entries[0].text
        return wrote("合起来") if "各部分的摘要" in text else wrote("一部分")

    model = Script(*[write] * 20, traits=replace(TRAITS, context_window=16_000))
    assert await Summarizer(model)(talk(60, 200)) == "合起来"
    assert len(model.requests) >= 3


async def test_an_empty_or_refused_summary_is_an_error() -> None:
    with pytest.raises(ValueError, match="摘要"):
        await Summarizer(Script(Say("")))(talk(1))
    with pytest.raises(ValueError, match="摘要"):
        await Summarizer(Script(Say("不行", stop=StopReason.REFUSED)))(talk(1))


async def test_after_a_long_silence_old_results_go_even_when_there_is_room() -> None:
    def talked(*, silent: bool) -> Rig:
        rig = rig_with(*(looks(f"c{n}") for n in range(8)), Say("好"), tools=[reader()])
        rig.caps["context"] = ContextPorts(store=rig.files, cache_expired=silent)
        return rig

    fresh = await talked(silent=False).run()
    assert not fresh.of(EventType.CONTEXT_CLEARED)
    rig = talked(silent=False)
    rig.tools = [reader(answer=sentence)]
    await rig.run()
    rig.ask("隔了一天再来")
    rig.model.steps = [Say("好")]
    rig.caps["context"] = replace(rig.caps["context"], cache_expired=True)
    await rig.run()
    (cleared,) = rig.of(EventType.CONTEXT_CLEARED)
    assert cleared["reason"] == "idle" and cleared["cleared"] == 3


async def test_only_what_can_be_looked_up_again_is_cleared() -> None:
    def outside(id_: str, tokens: int) -> Say:
        return replace(asks(call(id_, "mail__send", n=1)), usage=used(tokens))

    sent = reader("mail__send", effect=ToolEffect.EXTERNAL, answer="寄出去了" + "内容" * 200)
    steps = [outside(f"s{n}", 1_000) for n in range(4)] + [looks(f"c{n}", 9_000) for n in range(7)]
    rig = rig_with(*steps, looks("c7", 11_500), Say("好"), tools=[sent, reader(answer=sentence)])
    await rig.run()
    for n in range(4):
        rig.decide(f"s{n}", status="approved")
        await rig.run()
    assert rig.end is End.FINISHED and rig.of(EventType.CONTEXT_CLEARED)
    shown = results_in(rig.model.requests[-1])
    assert all("寄出去了" in shown[f"s{n}"] for n in range(4))
    assert "已清除" in shown["c0"] and "内容" in shown["c7"]


def results_in(request: ModelRequest) -> dict[str, str]:
    return {
        block["tool_use_id"]: str(block["content"])
        for entry in request.entries
        if entry.kind is EntryKind.RESULTS
        for block in entry.content
    }


async def test_with_compaction_off_it_only_clears() -> None:
    writer = Writer()
    steps = [looks(f"c{n}", 17_000) for n in range(8)]
    rig = rig_with(*steps, Say("好"), writer=writer, tools=[reader(answer=sentence)])
    rig.spec["compaction"] = CompactionSpec(enabled=False)
    await rig.run()
    assert rig.end is End.FINISHED and not writer.given
    assert rig.of(EventType.CONTEXT_CLEARED) and not rig.of(EventType.CONTEXT_COMPACTED)


async def test_the_page_is_told_how_full_it_is() -> None:
    rig = rig_with(looks("c1", 1_000), Say("好", usage=Usage()), tools=[reader(answer=sentence)])
    rig.caps["context"] = ContextPorts(window_assumed=True)
    await rig.run()
    first, second = rig.of(EventType.CONTEXT_USAGE)
    assert (first["tokens"], first["basis"]) == (1_000, "usage")
    assert second["basis"] == "usage" and second["tokens"] > 1_050
    assert first["window_assumed"] is True and first["context_window"] == 20_000
    assert first["effective_window"] == 18_000
    assert first["thresholds"] == {"clear": 10_800, "compact": 14_400}
    assert second["composition"]["tool_results"] > 900 and second["composition"]["summary"] == 0


def test_chinese_and_english_are_weighed_apart() -> None:
    assert estimate_text("字" * 1_000) == 800 and estimate_text("a" * 1_000) == 400
    mixed = "字" * 500 + "a" * 500
    assert estimate_text(mixed) == 600
    assert estimate_text(mixed[: chars_for("字" * 1_000, 100)]) == 100
