"""网关里不碰数据库、不连网络的部分：供应商方言、能力与参数、线路、读写器、转换器。"""

from __future__ import annotations

import json
import uuid
from collections import Counter

import pytest
from atlas_modelgateway.gateway.capability import CapabilityGate, ParamPolicy
from atlas_modelgateway.gateway.format.codecs import AnthropicCodec, OutContext, wrap_signature
from atlas_modelgateway.gateway.format.convert import AnthropicToOpenAI
from atlas_modelgateway.gateway.format.sse import SSEEvent
from atlas_modelgateway.gateway.kernel import (
    AccountRef,
    FailureKind,
    Format,
    GatewayError,
    Interface,
    ModelCaps,
    ParamPlan,
    RequestSummary,
    Route,
    ThinkingSupport,
    UpstreamFailure,
)
from atlas_modelgateway.gateway.routing import (
    AccountIssue,
    FailurePolicy,
    RouteHealth,
    RouteSelector,
    StickyPlacement,
)
from atlas_modelgateway.provider import ProviderCatalog, join_url
from atlas_modelgateway.shared.kernel import PlainSecret
from atlas_modelgateway.shared.params import (
    ParamSpec,
    ParamStyle,
    ValueType,
    render,
    resolve_style,
    spec_problems,
    style_problems,
)

CATALOG = ProviderCatalog()


def _route(provider: str = "anthropic", upstream: str = "claude-opus-5", **kw) -> Route:
    account = AccountRef(
        uuid=kw.pop("account_uuid", uuid.uuid4()),
        provider=provider,
        endpoints=kw.pop("endpoints", {Format.ANTHROPIC: "https://api.example.com"}),
        secret=PlainSecret("sk-test"),
    )
    return Route(uuid=uuid.uuid4(), model="m", account=account, upstream_model=upstream, **kw)


# ── 供应商方言 ─────────────────────────────────────────────────────────


def test_url_keeps_query_and_fills_model() -> None:
    assert (
        join_url(
            "https://r.openai.azure.com/openai/deployments/{model}?api-version=2024-10-21",
            "/chat/completions",
            "gpt",
        )
        == "https://r.openai.azure.com/openai/deployments/gpt/chat/completions?api-version=2024-10-21"
    )


@pytest.mark.parametrize(
    ("provider", "status", "body", "kind"),
    [
        (
            "openai",
            429,
            {"error": {"type": "insufficient_quota", "code": "insufficient_quota"}},
            FailureKind.NO_BALANCE,
        ),
        ("deepseek", 429, {"error": {"type": "rate_limit"}}, FailureKind.RATE_LIMITED),
        (
            "anthropic",
            529,
            {"type": "error", "error": {"type": "overloaded_error"}},
            FailureKind.OVERLOADED,
        ),
        ("deepseek", 402, {"error": {"message": "Insufficient Balance"}}, FailureKind.NO_BALANCE),
        (
            "anthropic",
            401,
            {"type": "error", "error": {"type": "authentication_error"}},
            FailureKind.AUTH_FAILED,
        ),
        (
            "anthropic",
            400,
            {"type": "error", "error": {"type": "invalid_request_error"}},
            FailureKind.BAD_REQUEST,
        ),
        # 输入超过上下文长度：有错误码的按错误码（llama.cpp、OpenAI），没有的按说明里的措辞
        (
            "custom_openai",
            400,
            {"error": {"code": 400, "type": "exceed_context_size_error", "message": "request (3)"}},
            FailureKind.CONTEXT_LENGTH_EXCEEDED,
        ),
        (
            "openai",
            400,
            {"error": {"type": "invalid_request_error", "code": "context_length_exceeded"}},
            FailureKind.CONTEXT_LENGTH_EXCEEDED,
        ),
        (
            "anthropic",
            400,
            {"error": {"type": "invalid_request_error", "message": "prompt is too long: 3 > 2"}},
            FailureKind.CONTEXT_LENGTH_EXCEEDED,
        ),
        (
            "anthropic",
            None,
            {"type": "error", "error": {"type": "overloaded_error"}},
            FailureKind.OVERLOADED,
        ),
    ],
)
def test_classify(provider: str, status: int | None, body: dict, kind: FailureKind) -> None:
    raw = json.dumps(body).encode()
    failure = CATALOG.dialect(provider).classify(
        status, {"retry-after": "7"}, raw if status else body
    )
    assert failure.kind is kind
    if status:
        assert failure.retry_after_s == 7
    rejected = kind in (FailureKind.BAD_REQUEST, FailureKind.CONTEXT_LENGTH_EXCEEDED)
    assert (failure.body is not None) is rejected


def test_deepseek_usage_reads_its_own_cache_fields() -> None:
    raw = {
        "prompt_tokens": 50_000,
        "prompt_cache_hit_tokens": 48_000,
        "prompt_cache_miss_tokens": 2_000,
        "completion_tokens": 800,
    }
    usage = CATALOG.dialect("deepseek").usage(Format.OPENAI, raw)
    assert (usage.input, usage.cache_hit, usage.output) == (2_000, 48_000, 800)
    # 按标准字段读就会读成没命中
    standard = CATALOG.dialect("custom_openai").usage(Format.OPENAI, raw)
    assert (standard.input, standard.cache_hit) == (50_000, 0)


def test_auth_styles() -> None:
    assert CATALOG.dialect("anthropic").auth(Format.ANTHROPIC, "k")["x-api-key"] == "k"
    assert CATALOG.dialect("deepseek").auth(Format.ANTHROPIC, "k") == {"Authorization": "Bearer k"}
    assert CATALOG.dialect("azure").auth(Format.OPENAI, "k") == {"api-key": "k"}
    assert CATALOG.dialect("vllm").auth(Format.OPENAI, "") == {}


# ── 能力与参数 ─────────────────────────────────────────────────────────

#: 测试用的写法（和迁移里内置的 standard、qwen 同样的写法，只留用得到的）
STYLES = {
    "standard": ParamStyle(
        "standard",
        "标准",
        templates={
            "anthropic": {
                "thinking": {
                    "adaptive": {"thinking": {"type": "adaptive"}},
                    "budget": {
                        "thinking": {"type": "enabled", "budget_tokens": "{thinking_budget}"}
                    },
                    "off": {"thinking": {"type": "disabled"}},
                },
                "thinking_display": {"*": {"thinking": {"display": "{value}"}}},
                "effort": {"*": {"output_config": {"effort": "{value}"}}},
                "temperature": {"*": {"temperature": "{value}"}},
            },
            "openai": {"effort": {"*": {"reasoning_effort": "{value}"}}},
        },
    ),
    "qwen": ParamStyle(
        "qwen",
        "通义千问",
        base="standard",
        templates={
            "openai": {
                "thinking": {
                    "adaptive": {"enable_thinking": True},
                    "budget": {"enable_thinking": True, "thinking_budget": "{thinking_budget}"},
                    "off": {"enable_thinking": False},
                }
            }
        },
    ),
}
STANDARD = resolve_style("standard", STYLES)
CLAUDE = ModelCaps(
    tools=True,
    vision=True,
    thinking=ThinkingSupport.OPTIONAL,
    max_output=128_000,
    params=(
        ParamSpec("thinking", choices=("adaptive", "off"), default="adaptive"),
        ParamSpec("effort", default="high"),
        ParamSpec("thinking_display"),
    ),
    history_thinking="keep",
    off_max_effort="high",
)


def _plan(params: dict, caps: ModelCaps = CLAUDE, *, max_output: int | None = None, **kw):
    route = _route(style=kw.pop("style", STANDARD), **kw)
    summary = RequestSummary(model="m", params=params, max_output=max_output)
    return ParamPolicy.decide(summary, caps, route)


def test_unregistered_keys_are_dropped_and_defaults_filled() -> None:
    """Claude 5 不收温度：没登记就去掉、记一笔；没给的思考、力度按登记的默认值补。"""
    plan = _plan({"temperature": 0.2}, max_output=64_000)
    assert plan.params == {"thinking": "adaptive", "effort": "high"}
    assert any("temperature" in n for n in plan.notes)
    assert plan.max_output == 64_000
    assert plan.fragment(Format.ANTHROPIC).fragment == {
        "thinking": {"type": "adaptive"},
        "output_config": {"effort": "high"},
    }


def test_value_outside_choices_falls_back_to_default() -> None:
    """只有固定额度思考的模型（haiku 那样）：调用方要 adaptive 不在可选值里，用登记的默认值。"""
    haiku = ModelCaps(
        params=(
            ParamSpec("thinking", choices=("budget", "off"), default="budget"),
            ParamSpec("thinking_budget", default=16_000),
        )
    )
    plan = _plan({"thinking": "adaptive"}, haiku, max_output=8_000)
    assert plan.params == {"thinking": "budget", "thinking_budget": 7_999}
    assert plan.fragment(Format.ANTHROPIC).fragment == {
        "thinking": {"type": "enabled", "budget_tokens": 7_999}
    }


def test_off_lowers_effort_and_unregistered_thinking_is_never_sent() -> None:
    plan = _plan({"thinking": "off", "effort": "max"})
    assert plan.params["thinking"] == "off" and plan.params["effort"] == "high"
    # 思考关不掉的模型（MiniMax 那样）：不登记思考，传了也不发
    minimax = ModelCaps(max_output=32_768, thinking=ThinkingSupport.ALWAYS_ON)
    plan = _plan({"thinking": "off"}, minimax, max_output=64_000)
    assert plan.params == {}
    assert plan.max_output == 32_768
    assert plan.strip_history_thinking


def test_thinking_display_only_when_registered_and_thinking_on() -> None:
    plan = _plan({"thinking_display": "summarized"})
    assert plan.fragment(Format.ANTHROPIC).fragment["thinking"] == {
        "type": "adaptive",
        "display": "summarized",
    }
    plan = _plan({"thinking": "off", "thinking_display": "summarized"})
    assert "thinking_display" not in plan.params
    no_display = ModelCaps(params=(ParamSpec("thinking", choices=("adaptive", "off")),))
    plan = _plan({"thinking": "adaptive", "thinking_display": "summarized"}, no_display)
    assert plan.params == {"thinking": "adaptive"}


def test_qwen_style_writes_its_own_thinking_field_on_openai_routes() -> None:
    qwen = resolve_style("qwen", STYLES)
    caps = ModelCaps(params=(ParamSpec("thinking"), ParamSpec("thinking_budget")))
    plan = _plan({"thinking": "off"}, caps, style=qwen)
    assert plan.fragment(Format.OPENAI).fragment == {"enable_thinking": False}
    # Anthropic 格式的线路沿用基础写法
    assert plan.fragment(Format.ANTHROPIC).fragment == {"thinking": {"type": "disabled"}}
    plan = _plan({"thinking": "budget", "thinking_budget": 4_000}, caps, style=qwen)
    assert plan.fragment(Format.OPENAI).fragment == {
        "enable_thinking": True,
        "thinking_budget": 4_000,
    }


def test_style_without_a_template_reports_instead_of_guessing() -> None:
    caps = ModelCaps(params=(ParamSpec("thinking"),))
    plan = _plan({"thinking": "off"}, caps)
    rendered = plan.fragment(Format.OPENAI)
    assert rendered.fragment == {}
    assert any("没有思考的写法" in n for n in rendered.notes)


def test_custom_param_goes_to_its_field_only_on_its_accounts() -> None:
    account = uuid.uuid4()
    caps = ModelCaps(
        params=(
            ParamSpec(
                "enable_search",
                custom=True,
                type=ValueType.BOOL,
                field="enable_search",
                accounts=(str(account),),
            ),
        )
    )
    plan = _plan({"enable_search": True}, caps, account_uuid=account)
    assert plan.fragment(Format.OPENAI).fragment == {"enable_search": True}
    other = _plan({"enable_search": True}, caps)
    assert other.params == {}
    assert any("这条线路不用" in n for n in other.notes)


def test_render_merges_nested_fragments() -> None:
    out = render({"thinking": "adaptive", "thinking_display": "omitted"}, STANDARD, "anthropic", {})
    assert out.fragment == {"thinking": {"type": "adaptive", "display": "omitted"}}


def test_registration_and_style_are_validated() -> None:
    assert spec_problems([ParamSpec("thinking", choices=("adaptive", "never"))])
    assert spec_problems([ParamSpec("temperature", maximum=5)])
    assert spec_problems([ParamSpec("search", custom=True, type=ValueType.BOOL)])  # 没写字段
    assert spec_problems([ParamSpec("thinking", custom=True, field="x")])  # 和通用参数重名
    assert spec_problems([ParamSpec("effort", default="huge")])
    assert not spec_problems(list(CLAUDE.params))
    assert style_problems(ParamStyle("x", "x", templates={"openai": {"oops": {"*": {}}}}), [])
    assert style_problems(ParamStyle("x", "x", base="missing"), ["standard"])
    assert style_problems(
        ParamStyle("x", "x", templates={"anthropic": {"thinking": {"maybe": {}}}}), []
    )
    assert not style_problems(STYLES["qwen"], ["standard"])


def test_capability_rejects_images_and_unregistered_interfaces() -> None:
    gate = CapabilityGate()
    summary = RequestSummary(model="m", has_images=True)
    with pytest.raises(GatewayError) as err:
        gate.check("m", ModelCaps(tools=True), summary)
    assert "不能看图" in err.value.message
    embedding = ModelCaps(interfaces=frozenset({Interface.EMBEDDING}))
    with pytest.raises(GatewayError) as err:
        gate.check("m", embedding, RequestSummary(model="m"))
    assert "没有登记对话接口" in err.value.message


# ── 线路 ───────────────────────────────────────────────────────────────


def test_sticky_placement_is_stable_and_weighted() -> None:
    a, b = _route(weight=3), _route(weight=1)
    assert StickyPlacement.rank("s1", [a, b])[0] == StickyPlacement.rank("s1", [b, a])[0]
    wins = Counter(StickyPlacement.rank(f"s{i}", [a, b])[0].uuid for i in range(4000))
    assert 0.68 < wins[a.uuid] / 4000 < 0.82


async def test_pick_skips_cooling_and_abnormal_then_falls_back() -> None:
    health = RouteHealth(None)
    selector = RouteSelector(health)
    a, b = _route(priority=1), _route(priority=1)
    c = _route(priority=2)
    routes = [a, b, c]
    first = await selector.pick(routes, "s")
    assert first in (a, b)
    other = b if first is a else a
    await health.cool(first.uuid, 60)
    assert await selector.pick(routes, "s") is other
    await health.mark(other.account.uuid, AccountIssue.NO_BALANCE)
    assert await selector.pick(routes, "s") is c
    await health.cool(c.uuid, 30)
    # 全部不可用：冷却最早结束的那条
    assert await selector.pick(routes, "s") is c
    assert await selector.pick([other], "s") is None


def test_failure_policy() -> None:
    f = lambda kind, **kw: UpstreamFailure(kind, "x", **kw)  # noqa: E731
    assert not FailurePolicy.verdict(f(FailureKind.BAD_REQUEST)).switch
    assert not FailurePolicy.verdict(f(FailureKind.CONTEXT_LENGTH_EXCEEDED)).switch
    assert FailurePolicy.verdict(f(FailureKind.RATE_LIMITED, retry_after_s=5)).cool_route_s == 5
    assert FailurePolicy.verdict(f(FailureKind.NO_BALANCE)).account_issue is AccountIssue.NO_BALANCE


# ── 读写器 ─────────────────────────────────────────────────────────────

CODEC = AnthropicCodec()


def test_anthropic_summarize() -> None:
    body = {
        "model": "deepseek-v4-pro",
        "max_tokens": 64000,
        "stream": True,
        "thinking": {"type": "adaptive"},
        "temperature": 0.2,
        "tools": [{"name": "read"}],
        "messages": [
            {
                "role": "user",
                "content": [{"type": "image", "source": {"type": "base64", "data": "AAAA" * 1000}}],
            },
            {
                "role": "assistant",
                "content": [
                    {"type": "thinking", "thinking": "…", "signature": wrap_signature("abc", "sig")}
                ],
            },
        ],
    }
    s = CODEC.summarize(body, {"X-Session-Id": "t1"}, Interface.CHAT)
    assert (s.model, s.stream, s.session_key, s.has_images, s.has_tools) == (
        "deepseek-v4-pro",
        True,
        "t1",
        True,
        True,
    )
    assert s.params == {"thinking": "adaptive", "temperature": 0.2}
    assert s.max_output == 64000
    # 请求体里的 params 覆盖标准字段
    s = CODEC.summarize({**body, "params": {"thinking": "off", "x": 1}}, {}, Interface.CHAT)
    assert s.params == {"thinking": "off", "temperature": 0.2, "x": 1}
    thinking = CODEC.summarize(
        {"model": "m", "thinking": {"type": "enabled", "budget_tokens": 9, "display": "omitted"}},
        {},
        Interface.CHAT,
    ).params
    assert thinking == {"thinking": "budget", "thinking_budget": 9, "thinking_display": "omitted"}
    assert s.thinking_stamps == {"abc"}
    assert s.approx_input_tokens < 50  # base64 不算


def test_chinese_is_not_estimated_like_english() -> None:
    """count_tokens 估算时用：中文按英文的比例算会少一半以上，调用方就压缩得太晚。"""

    def tokens(text: str) -> int:
        body = {"model": "m", "messages": [{"role": "user", "content": text}]}
        return CODEC.summarize(body, {}, Interface.CHAT).approx_input_tokens

    assert tokens("a" * 3000) == pytest.approx(1000, abs=5)
    assert tokens("汉" * 3000) == pytest.approx(2000, abs=5)


def test_anthropic_apply_history_by_stamp() -> None:
    body = {
        "model": "m",
        "max_tokens": 100,
        "temperature": 0.3,
        "top_p": 0.9,
        "messages": [
            {
                "role": "assistant",
                "content": [
                    {
                        "type": "thinking",
                        "thinking": "a",
                        "signature": wrap_signature("same", "orig"),
                    },
                    {
                        "type": "thinking",
                        "thinking": "b",
                        "signature": wrap_signature("other", "x"),
                    },
                    {"type": "text", "text": "hi"},
                ],
            },
        ],
    }
    plan = ParamPlan(upstream_model="up", stamp="same")
    out = CODEC.apply(CODEC.strip({**body, "output_config": {"effort": "high"}}), plan)
    # 参数字段先去掉，由写法按上游格式另写
    assert out["model"] == "up" and "thinking" not in out and "output_config" not in out
    assert "temperature" not in out and "top_p" not in out
    blocks = out["messages"][0]["content"]
    assert [b.get("signature") for b in blocks if b["type"] == "thinking"] == ["orig"]
    assert body["messages"][0]["content"][0]["signature"].startswith("atlas1:")  # 原请求没被改


def test_anthropic_outgoing_wraps_signature_and_restores_model() -> None:
    ctx = OutContext(model="deepseek-v4-pro", stamp="st")
    start = SSEEvent.of(
        {"type": "message_start", "message": {"model": "up-model", "usage": {"input_tokens": 3}}},
        "message_start",
    )
    assert CODEC.outgoing(start, ctx).json()["message"]["model"] == "deepseek-v4-pro"
    sig = SSEEvent.of(
        {
            "type": "content_block_delta",
            "index": 0,
            "delta": {"type": "signature_delta", "signature": "S"},
        },
        "content_block_delta",
    )
    assert CODEC.outgoing(sig, ctx).json()["delta"]["signature"] == "atlas1:st:S"
    assert CODEC.inspect(start, ctx).usage == {"input_tokens": 3}


# ── 转换器 ─────────────────────────────────────────────────────────────

A2O = AnthropicToOpenAI(CATALOG.dialect("deepseek"))


def test_anthropic_to_openai_request() -> None:
    body = {
        "model": "up",
        "max_tokens": 100,
        "stream": True,
        "system": [{"type": "text", "text": "你是助手", "cache_control": {"type": "ephemeral"}}],
        "tools": [{"name": "read", "description": "读文件", "input_schema": {"type": "object"}}],
        "tool_choice": {"type": "any"},
        "messages": [
            {"role": "user", "content": "读一下"},
            {
                "role": "assistant",
                "content": [
                    {"type": "thinking", "thinking": "…", "signature": "s"},
                    {"type": "tool_use", "id": "t1", "name": "read", "input": {"path": "a"}},
                ],
            },
            {
                "role": "user",
                "content": [
                    {
                        "type": "tool_result",
                        "tool_use_id": "t1",
                        "content": [{"type": "text", "text": "内容"}],
                    },
                    {"type": "text", "text": "继续"},
                ],
            },
        ],
    }
    out, dropped = A2O.request(body)
    assert out["messages"][0] == {"role": "system", "content": "你是助手"}
    assert out["messages"][2]["tool_calls"][0]["function"] == {
        "name": "read",
        "arguments": '{"path": "a"}',
    }
    assert out["messages"][3] == {"role": "tool", "tool_call_id": "t1", "content": "内容"}
    assert out["messages"][4] == {"role": "user", "content": "继续"}
    assert out["tool_choice"] == "required" and out["stream_options"] == {"include_usage": True}
    assert {"cache_control", "thinking"} <= set(dropped)
    assert "temperature" not in out and "reasoning_effort" not in out


def test_openai_stream_to_anthropic_events() -> None:
    t = A2O.transcoder()
    chunks = [
        {
            "id": "c1",
            "model": "up",
            "choices": [{"index": 0, "delta": {"role": "assistant", "reasoning_content": "想"}}],
        },
        {"choices": [{"index": 0, "delta": {"content": "你"}}]},
        {"choices": [{"index": 0, "delta": {"content": "好"}}]},
        {
            "choices": [
                {
                    "index": 0,
                    "delta": {
                        "tool_calls": [
                            {
                                "index": 0,
                                "id": "call_1",
                                "function": {"name": "read", "arguments": '{"pa'},
                            }
                        ]
                    },
                }
            ]
        },
        {
            "choices": [
                {
                    "index": 0,
                    "delta": {
                        "tool_calls": [{"index": 0, "function": {"arguments": 'th": "/a"}'}}]
                    },
                }
            ]
        },
        {
            "choices": [
                {
                    "index": 0,
                    "delta": {
                        "tool_calls": [
                            {
                                "index": 1,
                                "id": "call_2",
                                "function": {"name": "x", "arguments": "{bad"},
                            }
                        ]
                    },
                }
            ]
        },
        {"choices": [{"index": 0, "delta": {}, "finish_reason": "tool_calls"}]},
        {
            "choices": [],
            "usage": {
                "prompt_tokens": 12_000,
                "prompt_cache_hit_tokens": 10_000,
                "prompt_cache_miss_tokens": 2_000,
                "completion_tokens": 300,
            },
        },
    ]
    events = []
    for c in chunks:
        events += t.feed(SSEEvent.of(c))
    events += t.feed(SSEEvent(None, "[DONE]"))
    names = [e.event for e in events]
    assert names[0] == "message_start" and names[-2:] == ["message_delta", "message_stop"]
    starts = [e.json()["content_block"]["type"] for e in events if e.event == "content_block_start"]
    assert starts == ["thinking", "text", "tool_use", "tool_use"]
    inputs = [
        e.json()["delta"]["partial_json"]
        for e in events
        if e.event == "content_block_delta" and e.json()["delta"]["type"] == "input_json_delta"
    ]
    assert json.loads(inputs[0]) == {"path": "/a"}
    assert json.loads(inputs[1]) == {"_raw_arguments": "{bad"}
    final = next(e.json() for e in events if e.event == "message_delta")
    assert final["delta"]["stop_reason"] == "tool_use"
    assert (
        final["usage"]["input_tokens"] == 2_000
        and final["usage"]["cache_read_input_tokens"] == 10_000
    )
    # 每个块都关上了
    assert names.count("content_block_start") == names.count("content_block_stop") == 4


async def test_stale_keepalive_disconnect_is_resent_once() -> None:
    """复用了上游已经关掉的空闲连接：换新连接重发一次，不当成上游故障（不进冷却）。"""
    import httpx
    from atlas_modelgateway.shared.kernel import Egress, FailureKind
    from atlas_modelgateway.shared.upstream import AddressGuard, UpstreamClient, UpstreamError

    attempts: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        attempts.append(1)
        if len(attempts) == 1:
            raise httpx.RemoteProtocolError("Server disconnected without sending a response.")
        return httpx.Response(200, json={"ok": True})

    client = UpstreamClient(
        guard=AddressGuard(enabled=False), transport=httpx.MockTransport(handler)
    )
    try:
        for stream in (False, True):
            attempts.clear()
            r = await client.send(
                "https://up.test/v1/messages",
                headers={},
                body={"x": 1},
                egress=Egress.DIRECT,
                stream=stream,
                read_timeout_s=5,
            )
            assert r.status_code == 200 and len(attempts) == 2
        # 重发也断：照旧算上游故障

        def always_down(request: httpx.Request) -> httpx.Response:
            raise httpx.RemoteProtocolError("Server disconnected without sending a response.")

        down = UpstreamClient(
            guard=AddressGuard(enabled=False), transport=httpx.MockTransport(always_down)
        )
        with pytest.raises(UpstreamError) as info:
            await down.send(
                "https://up.test/v1/messages",
                headers={},
                body={},
                egress=Egress.DIRECT,
                stream=False,
                read_timeout_s=5,
            )
        assert info.value.failure.kind is FailureKind.OVERLOADED
        await down.aclose()
    finally:
        await client.aclose()


# ── 迁移：预置规则搬成登记数据 ─────────────────────────────────────────


def _migration() -> object:
    import importlib.util
    from pathlib import Path

    import atlas_modelgateway

    path = (
        Path(atlas_modelgateway.__file__).parent
        / "migrations"
        / "versions"
        / "m0007_param_registry.py"
    )
    spec = importlib.util.spec_from_file_location("m0007", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_migration_turns_presets_into_registered_params() -> None:
    """存量行为不变：原来随版本发布的预置规则，迁移成同样的登记参数。"""
    m = _migration()
    base = {"kind": "chat", "vision": True, "max_output": 200_000}
    opus = m._registered(base, "chat", m._rule("anthropic", "claude-opus-5"))
    assert opus["interfaces"] == ["chat"] and "kind" not in opus
    keys = {p["key"]: p for p in opus["params"]}
    assert keys["thinking"] == {
        "key": "thinking",
        "choices": ["adaptive", "off"],
        "default": "adaptive",
    }
    assert keys["effort"]["default"] == "high" and "thinking_display" in keys
    assert "temperature" not in keys
    assert (opus["max_output"], opus["off_max_effort"], opus["history_thinking"]) == (
        128_000,
        "high",
        "keep",
    )
    caps = ModelCaps.from_json(opus)
    assert not spec_problems(list(caps.params))
    deepseek = m._registered({}, "chat", m._rule("deepseek", "deepseek-v4-pro"))
    assert {p["key"] for p in deepseek["params"]} == {"thinking", "temperature", "top_p", "top_k"}
    qwen = m._registered({}, "chat", m._rule("dashscope", "qwen3-max"))
    assert {p["key"]: p.get("default") for p in qwen["params"]}["thinking"] == "budget"
    minimax = m._registered({}, "chat", m._rule("minimax", "MiniMax-M3"))
    assert minimax["params"] == [] and minimax["history_thinking"] == "keep"
    unknown = m._registered({}, "embedding", m._rule("vllm", "bge-m3"))
    assert unknown == {"interfaces": ["embedding"], "history_thinking": "strip", "params": []}
    assert m._style_for("dashscope") == "qwen" and m._style_for("deepseek") == "standard"
