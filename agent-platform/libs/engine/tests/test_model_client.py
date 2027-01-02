from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator, Callable, Sequence
from typing import Any

import httpx
import pytest
from atlas_engine.contracts import (
    ContextOverflow,
    ModelBadRequest,
    ModelInterrupted,
    ModelNotAllowed,
    ModelRateLimited,
    ModelUnavailable,
    UnsupportedProtocol,
)
from atlas_engine.contracts.calls import CallResult, Outcome, results_entry
from atlas_engine.contracts.events import EventType
from atlas_engine.contracts.ledger import Entry, EntryKind, ToolDefinition
from atlas_engine.contracts.model import (
    ModelRequest,
    ModelTraits,
    Reply,
    Retracted,
    StopReason,
    TextPiece,
    user_says,
)
from atlas_engine.contracts.spec import ModelSpec
from atlas_engine.kernel.emit import emitting
from atlas_engine.kernel.page import PageWriter
from atlas_engine.model import ModelClient, ModelConnection, speaks

PROTOCOLS = ("anthropic", "openai")


def frame(data: Any, event: str | None = None) -> bytes:
    head = f"event: {event}\n" if event else ""
    text = data if isinstance(data, str) else json.dumps(data, ensure_ascii=False)
    return f"{head}data: {text}\n\n".encode()


def anthropic(*blocks: tuple[str, Any], stop: str | None = "end_turn", end: bool = True) -> bytes:
    usage = {"input_tokens": 10, "cache_read_input_tokens": 90, "output_tokens": 1}
    out = frame({"type": "message_start", "message": {"model": "m", "usage": usage}})
    for index, (kind, value) in enumerate(blocks):
        start = {"type": "content_block_start", "index": index}
        delta = {"type": "content_block_delta", "index": index}
        if kind == "text":
            out += frame({**start, "content_block": {"type": "text", "text": ""}})
            out += frame({**delta, "delta": {"type": "text_delta", "text": value}})
        elif kind == "think":
            out += frame({**start, "content_block": {"type": "thinking", "thinking": ""}})
            out += frame({**delta, "delta": {"type": "thinking_delta", "thinking": value}})
            out += frame({**delta, "delta": {"type": "signature_delta", "signature": "sig"}})
        else:
            call = {"type": "tool_use", "id": f"c{index}", "name": kind, "input": {}}
            out += frame({**start, "content_block": call})
            for part in (value[:4], value[4:]):
                out += frame({**delta, "delta": {"type": "input_json_delta", "partial_json": part}})
        out += frame({"type": "content_block_stop", "index": index})
    if stop:
        delta = {"stop_reason": stop}
        out += frame({"type": "message_delta", "delta": delta, "usage": {"output_tokens": 7}})
    return out + (frame({"type": "message_stop"}) if end else b"")


_OPENAI_STOP = {"end_turn": "stop", "tool_use": "tool_calls", "max_tokens": "length"}


def openai(*blocks: tuple[str, Any], stop: str | None = "end_turn", end: bool = True) -> bytes:
    out, calls = b"", 0
    for kind, value in blocks:
        if kind == "text":
            out += _chunk({"content": value})
        elif kind == "think":
            out += _chunk({"reasoning_content": value})
        else:
            head = {"id": f"c{calls}", "function": {"name": kind, "arguments": value[:4]}}
            out += _chunk({"tool_calls": [{"index": calls, **head}]})
            rest = {"index": calls, "function": {"arguments": value[4:]}}
            out += _chunk({"tool_calls": [rest]})
            calls += 1
    if stop and end:
        ending = {"delta": {}, "finish_reason": _OPENAI_STOP[stop]}
        out += frame({"model": "m", "choices": [ending]})
        usage = {
            "prompt_tokens": 100,
            "completion_tokens": 7,
            "prompt_tokens_details": {"cached_tokens": 90},
        }
        out += frame({"choices": [], "usage": usage}) + frame("[DONE]")
    return out


def _chunk(delta: dict[str, Any]) -> bytes:
    return frame({"model": "m", "choices": [{"delta": delta}]})


SAYS: dict[str, Callable[..., bytes]] = {"anthropic": anthropic, "openai": openai}


class Wire:
    def __init__(self, *answers: Any) -> None:
        self.answers = list(answers)
        self.sent: list[dict[str, Any]] = []
        self.requests: list[httpx.Request] = []

    async def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        self.sent.append(json.loads(request.content))
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        if isinstance(answer, httpx.Response):
            return answer
        return httpx.Response(200, content=answer)


def client(
    wire: Any, protocol: str, *, idle_s: float = 5, cache_ttl: str = "5m", **traits: Any
) -> ModelClient:
    return ModelClient(
        ModelSpec(model="m", max_output_tokens=100),
        ModelTraits("m", protocol, **traits),
        ModelConnection(
            httpx.AsyncClient(transport=httpx.MockTransport(wire)),
            "http://gw",
            idle_s=idle_s,
            cache_ttl=cache_ttl,
        ),
        api_key="sec_demo",
    )


async def read(model: ModelClient, entries: Sequence[Entry] = ()) -> tuple[list[Any], Reply]:
    request = ModelRequest(entries or [user_says("你好")], system="你是助手")
    seen = [piece async for piece in model.stream(request)]
    assert isinstance(seen[-1], Reply)
    return seen[:-1], seen[-1]


@pytest.fixture(autouse=True)
def _no_wait(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("atlas_engine.model.client._FIRST_WAIT_S", 0.0)


@pytest.mark.parametrize("protocol", PROTOCOLS)
async def test_both_protocols_build_the_same_reply(protocol: str) -> None:
    wire = Wire(
        SAYS[protocol](
            ("think", "先查天气"),
            ("text", "我来查"),
            ("weather", '{"city": "北京"}'),
            ("weather", '{"city": "上海"}'),
            stop="tool_use",
        )
    )
    _, reply = await read(client(wire, protocol))
    assert reply.stop is StopReason.TOOLS
    assert [(c.name, c.args) for c in reply.calls] == [
        ("weather", {"city": "北京"}),
        ("weather", {"city": "上海"}),
    ]
    assert reply.text == "我来查"
    assert reply.content[0]["type"] == "thinking" and reply.content[0]["thinking"] == "先查天气"
    assert (reply.usage.input_tokens, reply.usage.cache_read, reply.usage.output_tokens) == (
        10,
        90,
        7,
    )
    assert reply.protocol == protocol


@pytest.mark.parametrize("protocol", PROTOCOLS)
async def test_one_thought_is_shown_as_one_block(protocol: str) -> None:
    say = SAYS[protocol]
    wire = Wire(say(("think", "先想想"), ("text", "好")), say(("think", "再想"), ("text", "行")))
    model, page = client(wire, protocol), PageWriter()
    shown: list[tuple[EventType, dict[str, Any]]] = []
    with emitting(lambda kind, data: shown.append((kind, data))):
        for _ in range(2):
            page.asking()
            pieces, _reply = await read(model)
            for piece in pieces:
                page.piece(piece)
            page.seal()
    closed = [data for kind, data in shown if kind is EventType.THINKING_COMPLETED]
    assert [(one["block"], one["redacted"]) for one in closed] == [(0, False), (1, False)]


@pytest.mark.parametrize("protocol", PROTOCOLS)
async def test_half_written_arguments_are_marked_broken(protocol: str) -> None:
    wire = Wire(SAYS[protocol](("write", '{"path": "a.md", "con'), stop="tool_use"))
    _, reply = await read(client(wire, protocol))
    (call,) = reply.calls
    assert call.args == {} and call.broken.startswith("第 ")


@pytest.mark.parametrize("protocol", PROTOCOLS)
async def test_a_reply_cut_off_is_taken_back_and_asked_again(protocol: str) -> None:
    say = SAYS[protocol]
    wire = Wire(say(("text", "说到一"), stop=None, end=False), say(("text", "说完了")))
    seen, reply = await read(client(wire, protocol))
    assert [type(p) for p in seen] == [TextPiece, Retracted, TextPiece]
    assert reply.text == "说完了" and len(wire.sent) == 2
    assert reply.spent.output_tokens >= reply.usage.output_tokens


@pytest.mark.parametrize("protocol", PROTOCOLS)
async def test_redials_and_asking_again_share_three_tries(protocol: str) -> None:
    half = SAYS[protocol](("text", "半"), stop=None, end=False)
    wire = Wire(httpx.ConnectError("x"), half, httpx.Response(503), half, half)
    with pytest.raises(ModelInterrupted):
        await read(client(wire, protocol))
    assert len(wire.sent) == 4


def refused(protocol: str, status: int, category: str, **headers: str) -> httpx.Response:
    key = "category" if protocol == "anthropic" else "code"
    body = {"error": {"message": "x", key: category}}
    return httpx.Response(status, json=body, headers=headers)


@pytest.mark.parametrize("protocol", PROTOCOLS)
@pytest.mark.parametrize(
    ("status", "category", "error", "asked"),
    [
        (429, "model_busy", ModelRateLimited, 4),
        (502, "upstream_error", ModelUnavailable, 4),
        (429, "key_limit", ModelNotAllowed, 1),
        (400, "context_length_exceeded", ContextOverflow, 1),
        (400, "bad_request", ModelBadRequest, 1),
        (400, "never_heard_of", ModelBadRequest, 1),
    ],
)
async def test_each_category_has_one_action(
    protocol: str, status: int, category: str, error: type[Exception], asked: int
) -> None:
    wire = Wire(*[refused(protocol, status, category) for _ in range(5)])
    with pytest.raises(error):
        await read(client(wire, protocol))
    assert len(wire.sent) == asked


async def test_the_gateway_can_say_do_not_try_again() -> None:
    wire = Wire(refused("anthropic", 502, "upstream_error", **{"x-should-retry": "false"}))
    with pytest.raises(ModelUnavailable):
        await read(client(wire, "anthropic"))
    assert len(wire.sent) == 1


@pytest.mark.parametrize("protocol", PROTOCOLS)
async def test_keepalives_do_not_count_as_words(protocol: str) -> None:
    async def keepalives() -> AsyncIterator[bytes]:
        for _ in range(100):
            yield b": keepalive\n\n"
            await asyncio.sleep(0.01)

    answers = [httpx.Response(200, content=keepalives()), SAYS[protocol](("text", "好"))]
    wire = Wire(*answers)
    _, reply = await read(client(wire, protocol, idle_s=0.1))
    assert reply.text == "好" and len(wire.sent) == 2


async def test_an_error_in_the_stream_is_read_by_its_category() -> None:
    error = frame({"type": "error", "error": {"category": "context_length_exceeded"}}, "error")
    wire = Wire(anthropic(stop=None, end=False) + error)
    with pytest.raises(ContextOverflow):
        await read(client(wire, "anthropic"))


async def test_a_reply_in_the_wrong_format_is_asked_again() -> None:
    bad = anthropic(("write", '{"a": 1}'), stop="schema_enforcement_failed")
    _, reply = await read(client(Wire(bad, anthropic(("text", "好"))), "anthropic"))
    assert reply.calls == () and reply.text == "好"


async def test_interleaved_calls_without_an_index_stay_apart() -> None:
    def call(**given: Any) -> bytes:
        return _chunk({"tool_calls": [given]})

    wire = Wire(
        call(id="a", function={"name": "f", "arguments": '{"x"'})
        + call(id="b", function={"name": "g", "arguments": '{"y"'})
        + call(id="a", function={"arguments": ": 1}"})
        + call(id="b", function={"arguments": ": 2}"})
        + frame({"choices": [{"delta": {}, "finish_reason": "stop"}]})
    )
    _, reply = await read(client(wire, "openai"))
    assert reply.stop is StopReason.TOOLS
    assert [(c.id, c.name, c.args) for c in reply.calls] == [
        ("a", "f", {"x": 1}),
        ("b", "g", {"y": 2}),
    ]


def _history() -> list[Entry]:
    thought = {"type": "thinking", "thinking": "嗯", "signature": "s"}
    call = {"type": "tool_use", "id": "c1", "name": "read", "input": {"path": "a"}}
    picture = {"type": "image", "media_type": "image/png", "data": "AA=="}
    shown = [{"type": "text", "text": "看图"}, picture]
    return [
        user_says("看一下 a"),
        Entry(EntryKind.REPLY, [thought, call], protocol="anthropic", model="m"),
        results_entry([CallResult("c1", "read", shown)]),
        Entry(EntryKind.REPLY, [call | {"id": "c2"}], protocol="anthropic", model="m"),
        results_entry([CallResult("c2", "read", "没有这个文件", Outcome.FAILED)]),
        Entry(
            EntryKind.NOTICE,
            [
                {"type": "text", "name": "date", "key": "1", "text": "今天是 1 月 3 日"},
                {
                    "type": "tools_added",
                    "tools": [ToolDefinition("mail", "发邮件", {"type": "object"}).to_json()],
                },
            ],
        ),
    ]


async def _asked(protocol: str, **traits: Any) -> tuple[dict[str, Any], httpx.Request]:
    wire = Wire(SAYS[protocol](("text", "好")))
    tools = [ToolDefinition("read", "读", {"type": "object"})]
    request = ModelRequest(_history(), system="你是助手", tools=tools)
    await client(wire, protocol, **traits).ask(request)
    return wire.sent[0], wire.requests[0]


async def test_notices_and_new_tools_go_inline_when_the_model_takes_them() -> None:
    sent, request = await _asked("anthropic", inline_notes=True, inline_tools=True)
    assert [m["role"] for m in sent["messages"]] == [
        "user",
        "assistant",
        "user",
        "assistant",
        "user",
        "system",
    ]
    note, addition = sent["messages"][-1]["content"]
    assert "今天是 1 月 3 日" in note["text"] and "Atlas 平台" in note["text"]
    assert addition["type"] == "tool_addition"
    assert addition["tool"]["definition"]["name"] == "mail"
    assert [t["name"] for t in sent["tools"]] == ["read"]
    assert request.headers["anthropic-beta"] == "inline-tools-2026-09-15"
    assert sent["messages"][4]["content"][0]["is_error"] is True
    assert sent["params"]["thinking_display"] == "summarized"


async def test_otherwise_they_ride_in_the_user_message() -> None:
    sent, request = await _asked("anthropic")
    assert sent["messages"][-1]["role"] == "user"
    assert "今天是 1 月 3 日" in sent["messages"][-1]["content"][-1]["text"]
    assert [t["name"] for t in sent["tools"]] == ["read", "mail"]
    assert "anthropic-beta" not in request.headers


async def test_openai_results_say_failed_and_images_follow() -> None:
    sent, request = await _asked("openai")
    messages = sent["messages"]
    assert [m["role"] for m in messages] == [
        "system",
        "user",
        "assistant",
        "tool",
        "user",
        "assistant",
        "tool",
        "user",
    ]
    assert messages[4]["content"][1]["image_url"]["url"] == "data:image/png;base64,AA=="
    assert messages[6]["content"] == "失败：没有这个文件"
    assert "reasoning_content" not in messages[2]
    assert [t["function"]["name"] for t in sent["tools"]] == ["read", "mail"]
    assert request.headers["authorization"] == "Bearer sec_demo"


async def test_thinking_goes_back_only_to_the_model_that_wrote_it() -> None:
    sent, _ = await _asked("anthropic")
    assert sent["messages"][1]["content"][0]["type"] == "thinking"
    wire = Wire(anthropic(("text", "好")))
    other = ModelClient(
        ModelSpec(model="n"),
        ModelTraits("n", "anthropic"),
        ModelConnection(httpx.AsyncClient(transport=httpx.MockTransport(wire)), "http://gw"),
        api_key="k",
    )
    await other.ask(ModelRequest(_history()))
    assert [b["type"] for b in wire.sent[0]["messages"][1]["content"]] == ["tool_use"]


async def test_cache_marks_sit_on_the_opening_and_the_last_two_questions() -> None:
    sent, _ = await _asked("anthropic")
    marked = [
        index
        for index, message in enumerate(sent["messages"])
        if "cache_control" in message["content"][-1]
    ]
    assert sent["system"][0]["cache_control"] == {"type": "ephemeral"} and marked == [2, 4]
    wire = Wire(SAYS["anthropic"](("text", "好")))
    patient = client(wire, "anthropic", cache_ttl="1h")
    await patient.ask(ModelRequest(_history(), system="你是助手"))
    assert wire.sent[0]["system"][0]["cache_control"] == {"type": "ephemeral", "ttl": "1h"}


def test_an_unknown_mark_is_an_error_not_a_guess() -> None:
    assert speaks("anthropic") and speaks("openai") and not speaks("google")
    for mark in ("google", ""):
        with pytest.raises(UnsupportedProtocol):
            client(Wire(), mark)
