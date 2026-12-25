"""build_chat_model 造出来的真客户端，对着进程内的假模型网关跑一轮。

假模型（FakeListChatModel 之类）盖不到这一段：请求怎么发、流式怎么读、用量怎么取，而那恰恰是踩过坑的
地方（litellm 的 context_management 曾让流式整个崩掉，见 compat.py）。
网关按 Anthropic 的流式格式回答；「真的网关收不收这些参数」这里证明不了。
MCP 工具那条链路见 test_mcp_gateway.py。
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from typing import Any
from uuid import UUID

import pytest
from atlas_agent.providers.filesystem.base import MemoryFilesystem
from atlas_engine.contracts.events import EventType
from atlas_engine.contracts.spec import AgentSpec, LimitSpec, ModelSpec
from atlas_engine.runtime.models import build_chat_model
from atlas_engine.runtime.summarize import Summarizer
from langchain_core.messages import AIMessage, HumanMessage

from tests.graphs import context_pipeline
from tests.graphs import run_agent as run

RUN_ID = UUID("22222222-2222-2222-2222-222222222222")

type Block = dict[str, Any]


def _say(text: str) -> Block:
    return {"type": "text", "text": text}


def _think(text: str) -> Block:
    return {"type": "thinking", "thinking": text, "signature": "sig-1"}


def _use(name: str, **args: Any) -> Block:
    return {"type": "tool_use", "id": f"toolu_{name}", "name": name, "input": args}


def _sse(blocks: list[Block]) -> Iterator[bytes]:
    """一次回答拆成 Anthropic 的流式事件。"""

    def event(kind: str, **data: Any) -> bytes:
        body = json.dumps({"type": kind, **data}, ensure_ascii=False)
        return f"event: {kind}\ndata: {body}\n\n".encode()

    message = {
        "id": "msg_1", "type": "message", "role": "assistant", "model": "m", "content": [],
        "stop_reason": None, "stop_sequence": None,
        "usage": {"input_tokens": 12, "output_tokens": 1},
    }  # fmt: skip
    yield event("message_start", message=message)
    for i, block in enumerate(blocks):
        if block["type"] == "text":
            start = {"type": "text", "text": ""}
            deltas = [{"type": "text_delta", "text": block["text"]}]
        elif block["type"] == "thinking":
            start = {"type": "thinking", "thinking": "", "signature": ""}
            deltas = [
                {"type": "thinking_delta", "thinking": block["thinking"]},
                {"type": "signature_delta", "signature": block["signature"]},
            ]
        else:
            start = block | {"input": {}}
            args = json.dumps(block["input"], ensure_ascii=False)
            deltas = [{"type": "input_json_delta", "partial_json": args}]
        yield event("content_block_start", index=i, content_block=start)
        for delta in deltas:
            yield event("content_block_delta", index=i, delta=delta)
        yield event("content_block_stop", index=i)
    reason = "tool_use" if blocks[-1]["type"] == "tool_use" else "end_turn"
    yield event(
        "message_delta",
        delta={"stop_reason": reason, "stop_sequence": None},
        usage={"output_tokens": 7},
    )
    yield event("message_stop")


class FakeGateway:
    """按次序回答；记下每次请求的头和正文。"""

    def __init__(self) -> None:
        self.answers: list[list[Block]] = []
        self.requests: list[tuple[dict[str, str], dict[str, Any]]] = []
        gateway = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                headers = {k.lower(): v for k, v in self.headers.items()}
                gateway.requests.append((headers, body))
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                for chunk in _sse(gateway.answers.pop(0)):
                    self.wfile.write(chunk)

            def log_message(self, *_: Any) -> None: ...

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}/universal"


@pytest.fixture
def gateway() -> Iterator[FakeGateway]:
    fake = FakeGateway()
    thread = Thread(target=fake.server.serve_forever, kwargs={"poll_interval": 0.01})
    thread.start()
    yield fake
    fake.server.shutdown()
    thread.join()
    fake.server.server_close()


async def _run(gateway: FakeGateway, spec: AgentSpec, ask: str, **caps: Any) -> list[Any]:
    chat = build_chat_model(spec.model, base_url=gateway.url, api_key="sk-1", request_timeout_s=10)
    return [e async for e in run(spec, run_id=RUN_ID, model=chat, input_content=ask, **caps)]


async def test_stream_end_to_end(gateway: FakeGateway) -> None:
    gateway.answers = [[_say("OK")]]
    spec = AgentSpec(
        slug="stream",
        name="stream",
        system_prompt="You are terse.",
        model=ModelSpec(model="claude-opus-5", params={"effort": "low"}, max_output_tokens=256),
        limits=LimitSpec(timeout_s=20),
    )
    events = await _run(gateway, spec, "Reply with exactly: OK")
    types = [e.type for e in events]

    assert types[0] == EventType.RUN_STARTED
    assert EventType.RUN_FAILED not in types, events
    assert types[-1] == EventType.RUN_FINISHED
    assert types.count(EventType.MESSAGE_DELTA) >= 1
    usage = next(e.data for e in events if e.type == EventType.USAGE_UPDATED)
    assert usage["output_tokens"] == 7

    ((headers, body),) = gateway.requests
    assert headers["x-api-key"] == "sk-1"
    assert (body["model"], body["max_tokens"], body["stream"]) == ("claude-opus-5", 256, True)
    # 参数原样放在 params 里交给网关，不写成厂商的字段
    assert body["params"]["effort"] == "low"
    assert not body.keys() & {"thinking", "output_config", "temperature", "context_management"}


async def test_tools_produce_inspector_data(gateway: FakeGateway) -> None:
    """Inspector 的计划页（todos.updated）、工具页（tool.*）、文件页（file.written）都有数据。"""
    todos = [{"content": "算 1+1", "status": "pending"}, {"content": "写文件", "status": "pending"}]
    gateway.answers = [
        [_use("write_todos", todos=todos)],
        [_use("write_file", file_path="/result.txt", content="2")],
        [_say("写好了")],
    ]
    spec = AgentSpec(
        slug="tools",
        name="工具测试",
        system_prompt="你是助手。",
        model=ModelSpec(model="claude-sonnet-5", max_output_tokens=2048),
        tool_names=("write_todos", "filesystem"),
        limits=LimitSpec(timeout_s=20),
    )
    events = await _run(
        gateway,
        spec,
        "把 1+1 的结果写进 /result.txt。先列两条待办。",
        filesystem=MemoryFilesystem(),
    )
    types = [e.type for e in events]
    assert EventType.RUN_FAILED not in types, events
    assert EventType.TOOL_STARTED in types, "工具页无数据"
    assert types[-1] == EventType.RUN_FINISHED

    # todos 是全量快照（契约规则 1）
    plans = [e.data["todos"] for e in events if e.type is EventType.TODOS_UPDATED]
    assert [len(p) for p in plans] == [2]
    written = [e.data["path"] for e in events if e.type is EventType.FILE_WRITTEN]
    assert written == ["/result.txt"]
    # seq 仍严格递增无空洞
    assert [e.seq for e in events] == list(range(1, len(events) + 1))
    # 工具的结果带回给了模型
    assert len(gateway.requests) == 3
    assert "tool_result" in json.dumps(gateway.requests[1][1]["messages"])


async def test_thinking_model_summary_is_kept_when_compacting_mid_run(
    gateway: FakeGateway,
) -> None:
    """★ 不带工具的调用里，客户端把正文增量给成裸字符串、思考给成块，合起来是 [思考块, "正文"]。
    摘要就是这样一次调用：正文取不出来的话压缩会降级成直接丢掉早期对话。"""
    summary = "<analysis>草稿</analysis><summary>暗号是青山</summary>"
    gateway.answers = [[_think("先梳理一遍"), _say(summary)], [_say("好的")]]
    spec = AgentSpec(
        slug="long",
        name="长会话",
        system_prompt="p",
        model=ModelSpec(model="m-main", max_output_tokens=256),
        limits=LimitSpec(timeout_s=20),
    )
    summarizer = Summarizer(
        lambda s: build_chat_model(s, base_url=gateway.url, api_key="sk-1", request_timeout_s=10),
        model="m-summary",
    )
    history = [
        message
        for i in range(30)
        for message in (HumanMessage(content=f"第 {i} 问" + "数据" * 200), AIMessage(content="好"))
    ]
    context = context_pipeline(
        context_window=8_000, trigger_ratio=0.75, keep_recent_turns=3, summarizer=summarizer
    )
    events = await _run(gateway, spec, "继续", history=history, context=context)

    compacted = next(e.data for e in events if e.type is EventType.CONTEXT_COMPACTED)
    assert (compacted["degraded"], compacted["summary"]) == (False, "暗号是青山")
    assert [body["model"] for _, body in gateway.requests] == ["m-summary", "m-main"]
    assert "暗号是青山" in json.dumps(gateway.requests[1][1]["messages"], ensure_ascii=False)
