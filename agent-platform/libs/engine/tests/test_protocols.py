from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import atlas_engine
import pytest
from atlas_engine.contracts import UnsupportedProtocol
from atlas_engine.contracts.events import EventType
from atlas_engine.contracts.ledger import EntryKind
from atlas_engine.kernel.loop import End
from atlas_engine.model import registry
from atlas_engine.model.openai import OpenAIAdapter
from harness import Rig, Script, reader
from test_model_client import PROTOCOLS, SAYS, Wire, _no_wait, client

__all__ = ["_no_wait"]

SRC = Path(atlas_engine.__file__).parent
NAMES = re.compile(r"anthropic|openai|claude|gpt", re.I)


def talking(protocol: str, *answers: Any, **traits: Any) -> tuple[Rig, Wire]:
    wire = Wire(*answers)
    rig = Rig(Script(), tools=[reader(answer="晴，3 度")])
    rig.model = client(wire, protocol, context_window=200_000, **traits)  # type: ignore[assignment]
    return rig, wire


@pytest.mark.parametrize("protocol", PROTOCOLS)
async def test_the_same_script_leaves_the_same_ledger(protocol: str) -> None:
    say = SAYS[protocol]
    rig, wire = talking(
        protocol,
        say(("think", "先查"), ("text", "我查一下"), ("look", '{"n": 1}'), stop="tool_use"),
        say(("text", "北京晴")),
    )
    await rig.run()
    assert rig.end is End.FINISHED, rig.last
    assert rig.kinds() == ["user", "reply", "results", "reply"]
    reply = rig.journal.entries[1]
    assert [block["type"] for block in reply.content] == ["thinking", "text", "tool_use"]
    assert reply.content[2]["input"] == {"n": 1} and reply.protocol == protocol
    assert list(rig.results().values()) == [("done", "晴，3 度")]
    assert rig.journal.entries[-1].text == "北京晴"
    assert len(wire.sent) == 2 and "晴，3 度" in str(wire.sent[1])


@pytest.mark.parametrize("protocol", PROTOCOLS)
async def test_half_a_call_is_never_run(protocol: str) -> None:
    say = SAYS[protocol]
    rig, wire = talking(
        protocol,
        say(("text", "我查"), ("look", '{"n": 1}'), stop=None, end=False),
        say(("text", "不用查了")),
    )
    await rig.run()
    assert rig.end is End.FINISHED and not rig.tools[0].done and len(wire.sent) == 2
    shown = "".join(data["text"] for data in rig.of(EventType.MESSAGE_DELTA))
    assert shown == "我查不用查了" and rig.of(EventType.MESSAGE_RETRACTED)
    (completed,) = rig.of(EventType.MESSAGE_COMPLETED)
    assert completed["content"] == [{"type": "text", "text": "不用查了"}]


@pytest.mark.parametrize("mark", ["", "gemini"])
async def test_a_model_without_a_known_protocol_says_why_before_asking(mark: str) -> None:
    with pytest.raises(UnsupportedProtocol):
        talking(mark)


async def test_a_new_protocol_needs_only_its_adapter(monkeypatch: pytest.MonkeyPatch) -> None:
    class Pretend(OpenAIAdapter):
        mark = "pretend"
        path = "/pretend"

        def headers(self, key: str, request: Any, settings: Any) -> dict[str, str]:
            return {"x-pretend": key}

    monkeypatch.setitem(registry._ADAPTERS, "pretend", Pretend())
    say = SAYS["openai"]
    rig, wire = talking(
        "pretend",
        say(("look", '{"n": 1}'), stop="tool_use"),
        say(("text", "好")),
    )
    await rig.run()
    assert rig.end is End.FINISHED and wire.requests[0].url.path == "/pretend"
    assert {e.protocol for e in rig.journal.entries if e.kind is EntryKind.REPLY} == {"pretend"}


def test_only_the_adapters_know_protocol_names() -> None:
    known = {SRC / "model" / f"{name}.py" for name in ("anthropic", "openai", "registry")}
    found = [
        str(path.relative_to(SRC))
        for path in SRC.rglob("*.py")
        if path not in known and NAMES.search(path.read_text())
    ]
    assert found == []
