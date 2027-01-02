from __future__ import annotations

import json
from collections.abc import AsyncIterator
from decimal import Decimal
from typing import Any

import httpx
import pytest
from atlas_modelgateway.db.models import GwModelCall
from atlas_modelgateway.db.session import get_sessionmaker
from atlas_modelgateway.gateway.app import GatewayRuntime, build_runtime, create_gateway_app
from atlas_modelgateway.gateway.format import AddressGuard
from atlas_modelgateway.settings import get_settings
from atlas_tenancy import TenantScope
from gw_testkit import (
    TENANT_A,
    TENANT_B,
    FakeUpstream,
    RouteSpec,
    anthropic_events,
    anthropic_json,
    error,
    seed,
    sse,
)
from sqlalchemy import select


@pytest.fixture
def upstream() -> FakeUpstream:
    return FakeUpstream()


@pytest.fixture
async def gw(upstream: FakeUpstream) -> AsyncIterator[tuple[httpx.AsyncClient, GatewayRuntime]]:
    settings = get_settings().model_copy(
        update={"keepalive_interval_s": 0.05, "first_content_timeout_s": 2.0, "idle_timeout_s": 2.0}
    )
    runtime = build_runtime(
        settings, transport=upstream.transport(), guard=AddressGuard(enabled=False)
    )
    app = create_gateway_app(settings, runtime=runtime)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://gw") as client,
    ):
        yield client, runtime
    await runtime.upstream.aclose()


def _msg(model: str = "m1", **extra: Any) -> dict[str, Any]:
    return {
        "model": model,
        "max_tokens": 1000,
        "messages": [{"role": "user", "content": "你好"}],
        **extra,
    }


def _events(text: str) -> list[tuple[str | None, Any]]:
    out, name = [], None
    for line in text.splitlines():
        if line.startswith("event: "):
            name = line[7:]
        elif line.startswith("data: "):
            out.append((name, json.loads(line[6:])))
            name = None
    return out


async def _records(runtime: GatewayRuntime, tenant: Any = TENANT_A) -> list[GwModelCall]:
    await runtime.records.flush()
    with TenantScope.enter(tenant):
        async with get_sessionmaker()() as session:
            return list(await session.scalars(select(GwModelCall).order_by(GwModelCall.started_at)))


async def test_passthrough_rewrites_params_and_restores_model(gw, upstream: FakeUpstream) -> None:
    client, runtime = gw
    s = await seed(
        TENANT_A,
        routes=[RouteSpec("a.test")],
        price={"input": "4", "cache_hit": "0.4", "output": "16"},
    )
    upstream.on("a.test", anthropic_json(usage_in=2000, usage_out=800, cache_hit=48000))
    r = await client.post(
        "/v1/messages",
        headers={"x-api-key": s.secret},
        json=_msg(temperature=0.2, top_p=0.9, extra_field="kept"),
    )
    assert r.status_code == 200, r.text
    assert r.json()["model"] == "m1"
    sent = upstream.hits("a.test")[0]
    assert sent.path == "/anthropic/v1/messages"
    assert sent.body["model"] == "claude-opus-5"
    assert "temperature" not in sent.body and "top_p" not in sent.body
    assert sent.body["extra_field"] == "kept"
    assert sent.headers["x-api-key"] == "upstream-secret-a.test"
    [rec] = await _records(runtime)
    assert (rec.status, rec.input_tokens, rec.cache_hit_tokens, rec.output_tokens) == (
        "ok",
        2000,
        48000,
        800,
    )
    assert rec.cost == Decimal("0.040000")
    assert rec.notes["params"]


async def test_stream_end_repeats_the_input_usage(gw, upstream: FakeUpstream) -> None:
    client, _ = gw
    s = await seed(TENANT_A, routes=[RouteSpec("a.test")])
    upstream.on("a.test", sse(anthropic_events("你好呀", usage_in=50, usage_out=7)))
    r = await client.post(
        "/v1/messages", headers={"authorization": f"Bearer {s.secret}"}, json=_msg(stream=True)
    )
    [ended] = [data for name, data in _events(r.text) if name == "message_delta"]
    assert ended["usage"] == {"input_tokens": 50, "output_tokens": 7}


async def test_missing_output_usage_is_estimated_from_the_words_written(
    gw, upstream: FakeUpstream
) -> None:
    client, runtime = gw
    s = await seed(TENANT_A, routes=[RouteSpec("a.test")])
    start, ping, opened, *_ = anthropic_events("")
    start[1]["message"]["usage"]["output_tokens"] = 0
    words = [
        (
            "content_block_delta",
            {
                "type": "content_block_delta",
                "index": 0,
                "delta": {"type": "text_delta", "text": "汉"},
            },
        )
        for _ in range(30)
    ]
    upstream.on("a.test", sse([start, ping, opened, *words]))
    await client.post(
        "/v1/messages", headers={"authorization": f"Bearer {s.secret}"}, json=_msg(stream=True)
    )
    [rec] = await _records(runtime)
    assert (rec.output_tokens, rec.estimated) == (20, True)


async def test_stream_passthrough(gw, upstream: FakeUpstream) -> None:
    client, runtime = gw
    s = await seed(TENANT_A, routes=[RouteSpec("a.test")])
    upstream.on("a.test", sse(anthropic_events("你好呀", usage_in=50, usage_out=7)))
    r = await client.post(
        "/v1/messages", headers={"authorization": f"Bearer {s.secret}"}, json=_msg(stream=True)
    )
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream")
    events = _events(r.text)
    assert events[0][1]["message"]["model"] == "m1"
    assert [e[0] for e in events][-1] == "message_stop"
    [rec] = await _records(runtime)
    assert (rec.input_tokens, rec.output_tokens, rec.estimated) == (50, 7, False)


async def test_switch_route_on_error_after_200_before_content(gw, upstream: FakeUpstream) -> None:
    client, runtime = gw
    s = await seed(
        TENANT_A, routes=[RouteSpec("a.test", priority=1), RouteSpec("b.test", priority=2)]
    )
    overload = [
        anthropic_events()[0],
        (
            "error",
            {"type": "error", "error": {"type": "overloaded_error", "message": "Overloaded"}},
        ),
    ]
    upstream.on("a.test", sse(overload))
    upstream.on("b.test", sse(anthropic_events("来自 B")))
    r = await client.post("/v1/messages", headers={"x-api-key": s.secret}, json=_msg(stream=True))
    assert r.status_code == 200
    texts = [e[1]["delta"]["text"] for e in _events(r.text) if e[0] == "content_block_delta"]
    assert texts == ["来自 B"]
    assert "error" not in [e[0] for e in _events(r.text)]
    [rec] = await _records(runtime)
    assert [a["outcome"] for a in rec.attempts] == ["overloaded", "ok"]
    upstream.on("b.test", sse(anthropic_events("又是 B")))
    await client.post("/v1/messages", headers={"x-api-key": s.secret}, json=_msg(stream=True))
    assert len(upstream.hits("a.test")) == 1


async def test_402_marks_account_abnormal(gw, upstream: FakeUpstream) -> None:
    client, runtime = gw
    s = await seed(
        TENANT_A,
        routes=[
            RouteSpec("a.test", provider="deepseek", upstream_model="deepseek-v4-pro"),
            RouteSpec("b.test", priority=2),
        ],
    )
    upstream.on("a.test", error(402, {"error": {"message": "Insufficient Balance"}}))
    upstream.on("b.test", anthropic_json("B"))
    for _ in range(2):
        r = await client.post("/v1/messages", headers={"x-api-key": s.secret}, json=_msg())
        assert r.status_code == 200
    assert len(upstream.hits("a.test")) == 1
    account = s.accounts["a.test"]
    _, issues = await runtime.health.lookup([], [account])
    assert issues[account].issue.value == "no_balance"


async def test_all_routes_rate_limited(gw, upstream: FakeUpstream) -> None:
    client, _ = gw
    s = await seed(TENANT_A, routes=[RouteSpec("a.test"), RouteSpec("b.test")])
    upstream.on(
        "a.test",
        error(429, {"type": "error", "error": {"type": "rate_limit_error", "message": "slow"}}),
    )
    upstream.on(
        "b.test",
        error(429, {"type": "error", "error": {"type": "rate_limit_error", "message": "slow"}}),
    )
    r = await client.post("/v1/messages", headers={"x-api-key": s.secret}, json=_msg(stream=True))
    assert r.status_code == 429
    assert r.headers["x-should-retry"] == "false"
    assert r.json()["error"]["category"] == "model_busy"


def _empty_stream() -> list[tuple[str, Any]]:
    return [e for e in anthropic_events() if not e[0].startswith("content_block")]


async def test_single_route_failure_leaves_retry_to_sdk(gw, upstream: FakeUpstream) -> None:
    client, runtime = gw
    s = await seed(TENANT_A, routes=[RouteSpec("a.test")])
    upstream.on("a.test", sse(_empty_stream()))
    r = await client.post("/v1/messages", headers={"x-api-key": s.secret}, json=_msg(stream=True))
    assert r.status_code == 502
    assert r.json()["error"]["category"] == "upstream_error"
    assert "x-should-retry" not in r.headers
    [rec] = await _records(runtime)
    assert [a["outcome"] for a in rec.attempts] == ["overloaded"]


async def test_switched_routes_all_failing_tells_sdk_not_to_retry(
    gw, upstream: FakeUpstream
) -> None:
    client, _ = gw
    s = await seed(TENANT_A, routes=[RouteSpec("a.test"), RouteSpec("b.test")])
    upstream.on("a.test", sse(_empty_stream()))
    upstream.on("b.test", sse(_empty_stream()))
    r = await client.post("/v1/messages", headers={"x-api-key": s.secret}, json=_msg(stream=True))
    assert r.status_code == 502
    assert r.headers["x-should-retry"] == "false"


async def test_bad_request_is_not_retried_and_passes_upstream_body(
    gw, upstream: FakeUpstream
) -> None:
    client, _ = gw
    s = await seed(TENANT_A, routes=[RouteSpec("a.test"), RouteSpec("b.test")])
    body = {
        "type": "error",
        "error": {"type": "invalid_request_error", "message": "messages.0: bad"},
    }
    upstream.on("a.test", error(400, body))
    upstream.on("b.test", error(400, body))
    r = await client.post("/v1/messages", headers={"x-api-key": s.secret}, json=_msg())
    assert r.status_code == 400 and r.json() == body
    assert len(upstream.seen) == 1


async def test_context_overflow_has_its_own_category(gw, upstream: FakeUpstream) -> None:
    client, runtime = gw
    s = await seed(
        TENANT_A,
        routes=[
            RouteSpec("a.test", fmt="openai", provider="custom_openai"),
            RouteSpec("b.test", fmt="openai", provider="custom_openai"),
        ],
    )
    reason = "request (37455 tokens) exceeds the available context size (32768 tokens)"
    llama = {"error": {"code": 400, "type": "exceed_context_size_error", "message": reason}}
    upstream.on("a.test", error(400, llama))
    upstream.on("b.test", error(400, llama))
    r = await client.post("/universal/v1/messages", headers={"x-api-key": s.secret}, json=_msg())
    assert r.status_code == 400
    got = r.json()["error"]
    assert (got["type"], got["category"]) == ("invalid_request_error", "context_length_exceeded")
    assert got["message"].startswith("prompt is too long") and reason in got["message"]
    assert len(upstream.seen) == 1
    [rec] = await _records(runtime)
    assert rec.error_category == "context_length_exceeded"


async def test_obviously_too_long_input_is_stopped_at_the_gateway(
    gw, upstream: FakeUpstream
) -> None:
    client, _ = gw
    s = await seed(
        TENANT_A,
        routes=[RouteSpec("a.test")],
        caps={"tools": True, "vision": True, "context_window": 1000},
    )
    long = _msg(messages=[{"role": "user", "content": "汉" * 3000}])
    r = await client.post("/v1/messages", headers={"x-api-key": s.secret}, json=long)
    assert r.status_code == 400
    assert r.json()["error"]["category"] == "context_length_exceeded"
    assert upstream.seen == []


async def test_no_routes_left_when_accounts_abnormal(gw, upstream: FakeUpstream) -> None:
    client, _ = gw
    s = await seed(
        TENANT_A,
        routes=[RouteSpec("a.test", provider="deepseek", upstream_model="deepseek-v4-pro")],
    )
    upstream.on("a.test", error(402, {"error": {"message": "Insufficient Balance"}}))
    r1 = await client.post("/v1/messages", headers={"x-api-key": s.secret}, json=_msg())
    r2 = await client.post("/v1/messages", headers={"x-api-key": s.secret}, json=_msg())
    assert r1.status_code == r2.status_code == 503
    assert r2.json()["error"]["message"] == "这个模型暂时用不了，请换个模型"
    assert len(upstream.seen) == 1


async def test_admission_and_capability_rejections(gw, upstream: FakeUpstream) -> None:
    client, _ = gw
    s = await seed(TENANT_A, routes=[RouteSpec("a.test")])
    r = await client.post("/v1/messages", headers={"x-api-key": "sk-wrong"}, json=_msg())
    assert r.status_code == 401 and r.json()["error"]["type"] == "authentication_error"
    r = await client.post("/v1/messages", headers={"x-api-key": s.secret}, json=_msg("m2"))
    assert r.status_code == 403
    image = {
        "role": "user",
        "content": [
            {
                "type": "image",
                "source": {"type": "base64", "media_type": "image/png", "data": "AAAA"},
            }
        ],
    }
    r = await client.post(
        "/v1/messages", headers={"x-api-key": s.secret}, json={**_msg(), "messages": [image]}
    )
    assert r.status_code == 400 and "不能看图" in r.json()["error"]["message"]
    assert upstream.seen == []


async def test_budget_is_a_soft_limit(gw, upstream: FakeUpstream) -> None:
    client, runtime = gw
    s = await seed(
        TENANT_A,
        routes=[RouteSpec("a.test")],
        price={"input": "1000000", "output": "0"},
        budget=Decimal("1"),
    )
    upstream.on("a.test", anthropic_json(usage_in=2, usage_out=1))
    assert (
        await client.post("/v1/messages", headers={"x-api-key": s.secret}, json=_msg())
    ).status_code == 200
    await runtime.records.flush()
    import asyncio

    await asyncio.sleep(0.05)
    r = await client.post("/v1/messages", headers={"x-api-key": s.secret}, json=_msg())
    assert r.status_code == 429 and r.json()["error"]["category"] == "key_limit"


async def test_tenants_do_not_see_each_others_models(gw, upstream: FakeUpstream) -> None:
    client, _ = gw
    a = await seed(TENANT_A, routes=[RouteSpec("a.test")])
    await seed(TENANT_B, routes=[RouteSpec("b.test")])
    upstream.on("a.test", anthropic_json("A"))
    upstream.on("b.test", anthropic_json("B"))
    r = await client.post("/v1/messages", headers={"x-api-key": a.secret}, json=_msg())
    assert r.json()["content"][0]["text"] == "A"
    assert upstream.hits("b.test") == []


async def test_universal_to_openai_upstream_stream(gw, upstream: FakeUpstream) -> None:
    client, runtime = gw
    s = await seed(
        TENANT_A,
        routes=[
            RouteSpec("v.test", provider="deepseek", fmt="openai", upstream_model="deepseek-v4-pro")
        ],
    )
    chunks = [
        (
            None,
            {
                "id": "c",
                "model": "deepseek-v4-pro",
                "choices": [{"index": 0, "delta": {"reasoning_content": "想想"}}],
            },
        ),
        (None, {"choices": [{"index": 0, "delta": {"content": "答案"}}]}),
        (
            None,
            {
                "choices": [
                    {
                        "index": 0,
                        "delta": {
                            "tool_calls": [
                                {
                                    "index": 0,
                                    "id": "call_1",
                                    "function": {"name": "read", "arguments": '{"a": 1}'},
                                }
                            ]
                        },
                    }
                ]
            },
        ),
        (None, {"choices": [{"index": 0, "delta": {}, "finish_reason": "tool_calls"}]}),
        (
            None,
            {
                "choices": [],
                "usage": {
                    "prompt_tokens": 120,
                    "prompt_cache_hit_tokens": 100,
                    "prompt_cache_miss_tokens": 20,
                    "completion_tokens": 9,
                },
            },
        ),
        (None, "[DONE]"),
    ]
    upstream.on("v.test", sse(chunks))
    body = _msg(
        stream=True, tools=[{"name": "read", "input_schema": {"type": "object"}}], system="你是助手"
    )
    r = await client.post("/universal/v1/messages", headers={"x-api-key": s.secret}, json=body)
    assert r.status_code == 200, r.text
    sent = upstream.hits("v.test")[0]
    assert sent.path == "/openai/chat/completions"
    assert sent.body["messages"][0] == {"role": "system", "content": "你是助手"}
    assert sent.body["stream_options"] == {"include_usage": True}
    events = _events(r.text)
    blocks = [e[1]["content_block"]["type"] for e in events if e[0] == "content_block_start"]
    assert blocks == ["thinking", "text", "tool_use"]
    sigs = [
        e[1]["delta"]["signature"]
        for e in events
        if e[0] == "content_block_delta" and e[1]["delta"]["type"] == "signature_delta"
    ]
    assert sigs and sigs[0].startswith("atlas1:")
    final = next(e[1] for e in events if e[0] == "message_delta")
    assert final["delta"]["stop_reason"] == "tool_use"
    [rec] = await _records(runtime)
    assert (rec.input_tokens, rec.cache_hit_tokens, rec.output_tokens) == (20, 100, 9)
    assert rec.attempts[0]["path"] == "convert:openai"


def _openai_answer(text: str = "好") -> Any:
    return lambda _: httpx.Response(
        200,
        json={
            "id": "c",
            "model": "up",
            "choices": [{"index": 0, "message": {"role": "assistant", "content": text}}],
            "usage": {"prompt_tokens": 3, "completion_tokens": 1},
        },
    )


async def test_params_follow_registration_and_route_style(gw, upstream: FakeUpstream) -> None:
    client, runtime = gw
    caps = {
        "interfaces": ["chat"],
        "tools": True,
        "params": [
            {"key": "thinking", "choices": ["adaptive", "budget", "off"], "default": "budget"},
            {"key": "thinking_budget", "default": 8000},
            {"key": "temperature"},
            {"key": "enable_search", "custom": True, "type": "bool", "field": "enable_search"},
        ],
    }
    s = await seed(
        TENANT_A,
        routes=[
            RouteSpec(
                "q.test",
                provider="dashscope",
                fmt="openai",
                upstream_model="qwen3-max",
                param_style="qwen",
            )
        ],
        caps=caps,
    )
    upstream.on("q.test", _openai_answer())
    body = _msg(
        params={"thinking": "off", "temperature": 0.3, "enable_search": True, "effort": "max"}
    )
    r = await client.post("/universal/v1/messages", headers={"x-api-key": s.secret}, json=body)
    assert r.status_code == 200, r.text
    sent = upstream.hits("q.test")[0].body
    assert sent["enable_thinking"] is False and sent["temperature"] == 0.3
    assert sent["enable_search"] is True
    assert "params" not in sent and "reasoning_effort" not in sent and "thinking" not in sent
    [rec] = await _records(runtime)
    assert rec.notes["params_in"]["effort"] == "max"
    assert rec.notes["params_out"] == {
        "enable_thinking": False,
        "temperature": 0.3,
        "enable_search": True,
    }
    assert any("effort" in n for n in rec.notes["params"])

    upstream.on("q.test", _openai_answer())
    r = await client.post(
        "/universal/v1/messages", headers={"x-api-key": s.secret}, json=_msg(max_tokens=20_000)
    )
    assert r.status_code == 200, r.text
    sent = upstream.hits("q.test")[1].body
    assert (sent["enable_thinking"], sent["thinking_budget"]) == (True, 8000)
    upstream.on("q.test", _openai_answer())
    r = await client.post("/universal/v1/messages", headers={"x-api-key": s.secret}, json=_msg())
    assert "enable_thinking" not in upstream.hits("q.test")[2].body


async def test_standard_fields_from_external_clients_are_read_as_params(
    gw, upstream: FakeUpstream
) -> None:
    client, _ = gw
    s = await seed(TENANT_A, routes=[RouteSpec("a.test")])
    upstream.on("a.test", anthropic_json())
    r = await client.post(
        "/v1/messages",
        headers={"x-api-key": s.secret},
        json=_msg(thinking={"type": "disabled"}, output_config={"effort": "max"}, temperature=0.5),
    )
    assert r.status_code == 200, r.text
    sent = upstream.hits("a.test")[0].body
    assert sent["thinking"] == {"type": "disabled"}
    assert sent["output_config"] == {"effort": "high"}
    assert "temperature" not in sent


async def test_unregistered_interface_is_rejected(gw, upstream: FakeUpstream) -> None:
    client, _ = gw
    s = await seed(TENANT_A, routes=[RouteSpec("a.test")], kind="embedding")
    r = await client.post("/v1/messages", headers={"x-api-key": s.secret}, json=_msg())
    assert r.status_code == 400 and "对话接口" in r.text
    assert not upstream.hits("a.test")


async def test_keepalive_before_first_content(gw, upstream: FakeUpstream) -> None:
    client, _ = gw
    s = await seed(TENANT_A, routes=[RouteSpec("a.test")])
    upstream.on("a.test", sse(anthropic_events(), delay_s=0.12))
    r = await client.post("/v1/messages", headers={"x-api-key": s.secret}, json=_msg(stream=True))
    assert r.status_code == 200
    assert ": keepalive" in r.text
    assert _events(r.text)[-1][0] == "message_stop"


async def test_first_content_timeout_then_error_event(gw, upstream: FakeUpstream) -> None:
    client, runtime = gw
    s = await seed(TENANT_A, routes=[RouteSpec("a.test", first_content_timeout_s=1)])
    upstream.on("a.test", sse(anthropic_events(), delay_s=0.6))
    r = await client.post("/v1/messages", headers={"x-api-key": s.secret}, json=_msg(stream=True))
    assert r.status_code == 200
    events = _events(r.text)
    assert events[-1][0] == "error" and events[-1][1]["error"]["category"] == "upstream_timeout"
    [rec] = await _records(runtime)
    assert rec.status == "error" and rec.attempts[0]["outcome"] == "timeout"


async def test_models_and_count_tokens(gw, upstream: FakeUpstream) -> None:
    client, _ = gw
    s = await seed(
        TENANT_A,
        routes=[RouteSpec("a.test", fmt="openai", provider="vllm")],
        caps={"tools": True, "vision": True, "context_window": 32000},
    )
    r = await client.get("/v1/models", headers={"authorization": f"Bearer {s.secret}"})
    [m] = r.json()["data"]
    assert (
        m["id"] == "m1"
        and m["capabilities"]["vision"] is True
        and m["capabilities"]["context_window"] == 32000
    )
    r = await client.get("/universal/v1/models", headers={"x-api-key": s.secret})
    assert [m["id"] for m in r.json()["data"]] == ["m1"]
    r = await client.post(
        "/universal/v1/messages/count_tokens", headers={"x-api-key": s.secret}, json=_msg()
    )
    assert r.json()["estimated"] is True
    r = await client.post("/v1/messages/count_tokens", headers={"x-api-key": s.secret}, json=_msg())
    assert r.status_code == 400 and r.json()["error"]["category"] == "format_unsupported"


def _openai_chunks(text: str) -> list[dict[str, Any]]:
    out = []
    for line in text.splitlines():
        if line.startswith("data: ") and line[6:] != "[DONE]":
            out.append(json.loads(line[6:]))
    return out


def _openai_route() -> RouteSpec:
    return RouteSpec("v.test", provider="deepseek", fmt="openai", upstream_model="deepseek-v4-pro")


def _openai_json(text: str) -> Any:
    return lambda _: httpx.Response(
        200,
        json={
            "id": "c",
            "object": "chat.completion",
            "model": "deepseek-v4-pro",
            "choices": [
                {
                    "index": 0,
                    "message": {"role": "assistant", "content": text},
                    "finish_reason": "stop",
                }
            ],
            "usage": {"prompt_tokens": 10, "completion_tokens": 2, "total_tokens": 12},
        },
    )


async def test_openai_entry_passthrough_stream(gw, upstream: FakeUpstream) -> None:
    client, runtime = gw
    s = await seed(TENANT_A, routes=[_openai_route()])
    chunks = [
        (
            None,
            {
                "id": "c",
                "model": "deepseek-v4-pro",
                "choices": [{"index": 0, "delta": {"role": "assistant", "content": "你好"}}],
            },
        ),
        (
            None,
            {
                "id": "c",
                "model": "deepseek-v4-pro",
                "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}],
            },
        ),
        (
            None,
            {
                "id": "c",
                "model": "deepseek-v4-pro",
                "choices": [],
                "usage": {
                    "prompt_tokens": 30,
                    "prompt_cache_hit_tokens": 20,
                    "prompt_cache_miss_tokens": 10,
                    "completion_tokens": 5,
                },
            },
        ),
        (None, "[DONE]"),
    ]
    upstream.on("v.test", sse(chunks))
    body = {
        "model": "m1",
        "stream": True,
        "messages": [{"role": "user", "content": "hi"}],
        "logprobs": True,
    }
    r = await client.post(
        "/v1/chat/completions", headers={"authorization": f"Bearer {s.secret}"}, json=body
    )
    assert r.status_code == 200, r.text
    sent = upstream.hits("v.test")[0]
    assert sent.path == "/openai/chat/completions"
    assert sent.body["model"] == "deepseek-v4-pro" and sent.body["logprobs"] is True
    assert sent.body["stream_options"] == {"include_usage": True}
    out = _openai_chunks(r.text)
    assert {c["model"] for c in out} == {"m1"}
    assert all(c["choices"] for c in out) and r.text.rstrip().endswith("data: [DONE]")
    [rec] = await _records(runtime)
    assert (rec.input_tokens, rec.cache_hit_tokens, rec.output_tokens) == (10, 20, 5)
    assert rec.entry_format == "openai" and rec.attempts[0]["path"] == "direct"


async def test_openai_entry_non_stream(gw, upstream: FakeUpstream) -> None:
    client, _ = gw
    s = await seed(TENANT_A, routes=[_openai_route()])
    upstream.on("v.test", _openai_json("答案"))
    body = {"model": "m1", "messages": [{"role": "user", "content": "hi"}]}
    r = await client.post(
        "/v1/chat/completions", headers={"authorization": f"Bearer {s.secret}"}, json=body
    )
    data = r.json()
    assert data["model"] == "m1" and data["choices"][0]["message"]["content"] == "答案"
    assert data["usage"]["prompt_tokens"] == 10


async def test_format_entries_refuse_models_without_their_format(
    gw, upstream: FakeUpstream
) -> None:
    client, runtime = gw
    a = await seed(TENANT_A, model="ma", routes=[RouteSpec("a.test")])
    o = await seed(TENANT_A, model="mo", routes=[_openai_route()])
    upstream.on("a.test", anthropic_json("A"))
    upstream.on("v.test", lambda _: httpx.Response(500))
    r = await client.post(
        "/v1/chat/completions",
        headers={"authorization": f"Bearer {a.secret}"},
        json={"model": "ma", "stream": True, "messages": [{"role": "user", "content": "hi"}]},
    )
    assert r.status_code == 400 and r.headers["x-should-retry"] == "false"
    err = r.json()["error"]
    assert err["code"] == "format_unsupported" and "/universal/v1/messages" in err["message"]
    r = await client.post("/v1/messages", headers={"x-api-key": o.secret}, json=_msg("mo"))
    assert r.status_code == 400 and r.json()["error"]["category"] == "format_unsupported"
    assert upstream.hits("a.test") == [] and upstream.hits("v.test") == []
    records = await _records(runtime)
    assert [(x.entry_format, x.error_category) for x in records] == [
        ("openai", "format_unsupported"),
        ("anthropic", "format_unsupported"),
    ]


async def test_format_entry_skips_routes_of_other_formats(gw, upstream: FakeUpstream) -> None:
    client, runtime = gw
    s = await seed(TENANT_A, routes=[_openai_route(), RouteSpec("a.test", priority=2)])
    upstream.on("a.test", anthropic_json("A"))
    upstream.on("v.test", _openai_json("O"))
    r = await client.post("/v1/messages", headers={"x-api-key": s.secret}, json=_msg())
    assert r.status_code == 200 and r.json()["content"][0]["text"] == "A"
    assert upstream.hits("v.test") == []
    r = await client.post("/universal/v1/messages", headers={"x-api-key": s.secret}, json=_msg())
    assert r.status_code == 200 and r.json()["content"][0]["text"] == "O", r.text
    assert len(upstream.hits("v.test")) == 1 and len(upstream.hits("a.test")) == 1
    records = await _records(runtime)
    assert [(x.entry_format, x.attempts[0]["path"]) for x in records] == [
        ("anthropic", "direct"),
        ("universal", "convert:openai"),
    ]


def _gemini_chunks() -> list[tuple[None, Any]]:
    return [
        (
            None,
            {
                "candidates": [
                    {"content": {"role": "model", "parts": [{"text": "想一下", "thought": True}]}}
                ],
                "modelVersion": "gemini-2.5-flash",
            },
        ),
        (None, {"candidates": [{"content": {"role": "model", "parts": [{"text": "答案"}]}}]}),
        (
            None,
            {
                "candidates": [
                    {
                        "content": {
                            "role": "model",
                            "parts": [{"functionCall": {"name": "read", "args": {"path": "/a"}}}],
                        },
                        "finishReason": "STOP",
                    }
                ],
                "usageMetadata": {
                    "promptTokenCount": 50,
                    "cachedContentTokenCount": 10,
                    "candidatesTokenCount": 7,
                    "thoughtsTokenCount": 3,
                },
            },
        ),
    ]


async def test_universal_to_gemini_stream(gw, upstream: FakeUpstream) -> None:
    client, runtime = gw
    s = await seed(
        TENANT_A,
        routes=[
            RouteSpec("g.test", provider="gemini", fmt="google", upstream_model="gemini-2.5-flash")
        ],
    )
    upstream.on("g.test", sse(_gemini_chunks()))
    body = _msg(
        stream=True,
        system="你是助手",
        tools=[
            {
                "name": "read",
                "input_schema": {
                    "type": "object",
                    "additionalProperties": False,
                    "properties": {"path": {"type": "string"}},
                },
            }
        ],
        thinking={"type": "enabled", "budget_tokens": 2000},
        messages=[
            {"role": "user", "content": "hi"},
            {
                "role": "assistant",
                "content": [
                    {"type": "tool_use", "id": "t1", "name": "read", "input": {"path": "/x"}}
                ],
            },
            {
                "role": "user",
                "content": [{"type": "tool_result", "tool_use_id": "t1", "content": "内容"}],
            },
        ],
    )
    r = await client.post("/universal/v1/messages", headers={"x-api-key": s.secret}, json=body)
    assert r.status_code == 200, r.text
    sent = upstream.hits("g.test")[0]
    assert sent.path == "/google/models/gemini-2.5-flash:streamGenerateContent"
    assert sent.headers["x-goog-api-key"] == "upstream-secret-g.test"
    assert sent.body["systemInstruction"] == {"parts": [{"text": "你是助手"}]}
    assert sent.body["contents"][2]["parts"][0]["functionResponse"]["name"] == "read"
    assert "additionalProperties" not in json.dumps(sent.body["tools"])
    events = _events(r.text)
    assert [e[1]["content_block"]["type"] for e in events if e[0] == "content_block_start"] == [
        "thinking",
        "text",
        "tool_use",
    ]
    final = next(e[1] for e in events if e[0] == "message_delta")
    assert final["delta"]["stop_reason"] == "tool_use"
    [rec] = await _records(runtime)
    assert (rec.input_tokens, rec.cache_hit_tokens, rec.output_tokens) == (40, 10, 10)


BINDING_BETA = "thinking-binding-controls-2026-08-01"


def _with_dropped_thinking() -> list[tuple[str, Any]]:
    events = anthropic_events()
    events[0][1]["message"]["input_transformations"] = [
        {"type": "thinking_dropped", "path": "messages.1.content.0", "reason": reason}
        for reason in ("prefix_binding_mismatch", "prefix_binding_mismatch")
    ]
    return events


async def test_old_thinking_that_no_longer_matches_is_dropped_not_refused(
    gw, upstream: FakeUpstream
) -> None:
    client, runtime = gw
    s = await seed(TENANT_A, routes=[RouteSpec("a.test")])
    upstream.on("a.test", sse(_with_dropped_thinking()))
    r = await client.post(
        "/v1/messages",
        headers={"x-api-key": s.secret, "anthropic-beta": "inline-tools-2026-09-15"},
        json=_msg(stream=True, thinking={"type": "adaptive"}),
    )
    assert r.status_code == 200
    [sent] = upstream.hits("a.test")
    assert sent.body["thinking"]["type"] == "adaptive"
    assert sent.body["thinking"]["block_binding"] == {"prefix_mismatch_behavior": "drop_block"}
    assert sent.headers["anthropic-beta"] == f"inline-tools-2026-09-15,{BINDING_BETA}"
    [rec] = await _records(runtime)
    assert rec.notes["thinking_dropped"] == {"count": 2, "reasons": ["prefix_binding_mismatch"]}


async def test_old_thinking_control_is_only_sent_where_it_is_understood(
    gw, upstream: FakeUpstream
) -> None:
    client, _ = gw
    headers = {"anthropic-beta": "x"}
    off = await seed(TENANT_A, model="off", routes=[RouteSpec("a.test")])
    other = await seed(TENANT_A, model="other", routes=[RouteSpec("d.test", provider="deepseek")])
    always = await seed(
        TENANT_A,
        model="always",
        routes=[RouteSpec("b.test")],
        caps={"tools": True, "thinking": "always_on", "history_thinking": "keep"},
    )
    for host in ("a.test", "b.test", "d.test"):
        upstream.on(host, anthropic_json())
    asked = [
        (off, _msg("off", thinking={"type": "disabled"})),
        (other, _msg("other", thinking={"type": "adaptive"})),
        (always, _msg("always")),
    ]
    for s, body in asked:
        r = await client.post("/v1/messages", headers={"x-api-key": s.secret, **headers}, json=body)
        assert r.status_code == 200, r.text
    assert "block_binding" not in upstream.hits("a.test")[0].body["thinking"]
    assert "block_binding" not in upstream.hits("d.test")[0].body.get("thinking", {})
    for host in ("a.test", "d.test"):
        assert upstream.hits(host)[0].headers["anthropic-beta"] == "x"
    sent = upstream.hits("b.test")[0]
    assert sent.body["thinking"] == {
        "type": "adaptive",
        "block_binding": {"prefix_mismatch_behavior": "drop_block"},
    }
    assert sent.headers["anthropic-beta"] == f"x,{BINDING_BETA}"
