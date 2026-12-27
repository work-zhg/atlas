from __future__ import annotations

import json
from collections.abc import Iterator
from types import SimpleNamespace
from typing import Any
from uuid import UUID

import anthropic
import httpx
import pytest
from atlas_agent.providers.llm.model_platform import (
    ClientKey,
    ModelAdmission,
    ModelNotAllowed,
    ModelPlatformClient,
    ModelPlatformUnavailable,
    PlatformModel,
    reset_model_platform_cache,
)
from atlas_engine.contracts.events import EventType
from atlas_engine.contracts.spec import AgentSpec, ModelSpec
from atlas_engine.runtime.failures import GatewayFailureExplainer

from tests.fakes import raising_model
from tests.graphs import run_agent

RUN_ID = UUID("22222222-2222-2222-2222-222222222222")
AGENT = "33333333-3333-3333-3333-333333333333"


def _gateway_refusal(
    cls: type[anthropic.APIStatusError], status: int, category: str, message: str
) -> anthropic.APIStatusError:
    return cls(
        f"Error code: {status}",
        response=httpx.Response(status, request=httpx.Request("POST", "http://gw/v1/messages")),
        body={
            "type": "error",
            "error": {"type": _ANTHROPIC_TYPE[status], "message": message, "category": category},
        },
    )


_ANTHROPIC_TYPE = {
    400: "invalid_request_error",
    401: "authentication_error",
    403: "permission_error",
    429: "rate_limit_error",
    503: "overloaded_error",
}


async def _failed(exc: Exception) -> dict[str, Any]:
    spec = AgentSpec(slug="a", name="a", system_prompt="", model=ModelSpec(model="m1"))
    events = [
        e
        async for e in run_agent(
            spec=spec, model=raising_model(exc), run_id=RUN_ID, input_content="hi"
        )
    ]
    assert events[-1].type == EventType.RUN_FAILED
    return dict(events[-1].data)


async def test_model_removed_from_key_stops_the_run() -> None:
    exc = _gateway_refusal(
        anthropic.PermissionDeniedError, 403, "model_forbidden", "这把 Key 不能用模型 m1"
    )
    data = await _failed(exc)
    assert data["error_kind"] == "model_not_allowed"
    assert data["retryable"] is False
    assert "不在智能体的模型 Key 里" in data["message"]
    assert data["reason"] == "model_forbidden"


async def test_key_blocked_or_reset_mid_run_tells_the_user_to_resend() -> None:
    exc = _gateway_refusal(anthropic.AuthenticationError, 401, "key_invalid", "这把 Key 已停用")
    data = await _failed(exc)
    assert data["error_kind"] == "model_unavailable"
    assert "重发" in data["message"]


async def test_input_beyond_the_context_window_tells_the_user_what_to_do() -> None:
    exc = _gateway_refusal(
        anthropic.BadRequestError, 400, "context_length_exceeded", "prompt is too long"
    )
    data = await _failed(exc)
    assert data["error_kind"] == "context_overflow"
    assert data["retryable"] is False
    assert "新开一个对话" in data["message"]


def test_key_limit_is_refused() -> None:
    exc = _gateway_refusal(anthropic.RateLimitError, 429, "key_limit", "本月的预算已经用完")
    found = GatewayFailureExplainer.explain(exc)
    assert found is not None and found.kind == "model_not_allowed"
    assert "限额" in found.message


def test_no_route_suggests_another_model_without_provider_details() -> None:
    exc = _gateway_refusal(anthropic.APIStatusError, 503, "no_route", "这个模型暂时用不了")
    found = GatewayFailureExplainer.explain(exc)
    assert found is not None and found.kind == "model_unavailable"
    assert "换一个模型" in found.message and "模型管理员" in found.message
    assert "额度" not in found.message


def test_model_busy_is_not_reported_as_quota_used_up() -> None:
    exc = _gateway_refusal(anthropic.RateLimitError, 429, "model_busy", "全部可用线路都在冷却中")
    found = GatewayFailureExplainer.explain(exc)
    assert found is not None and found.kind == "model_rate_limited" and found.retryable
    assert "正忙" in found.message and "额度" not in found.message


def test_platform_outage_at_run_start_only_says_busy() -> None:
    from atlas_agent.executor.runtime import _classify_assembly_error

    outage = ModelPlatformUnavailable("模型管理平台返回 HTTP 500：Internal Server Error")
    kind, message, _ = _classify_assembly_error(outage)
    assert kind == "capability_unavailable"
    assert message == "系统忙不过来了，请稍后再试"
    refused = ModelNotAllowed("智能体「a」没有分配模型 m2，请换一个已分配的模型")
    assert _classify_assembly_error(refused)[1] == str(refused)


def test_other_failures_are_left_to_engine_classify() -> None:
    assert GatewayFailureExplainer.explain(RuntimeError("boom")) is None
    upstream = _gateway_refusal(anthropic.APIStatusError, 503, "upstream_error", "上游出错")
    assert GatewayFailureExplainer.explain(upstream) is None


_SETTINGS = SimpleNamespace(
    model_platform_url="http://platform",
    model_gateway_url="http://gw/universal",
    model_platform_timeout_s=5.0,
)


@pytest.fixture
def platform() -> Iterator[dict[str, Any]]:
    state: dict[str, Any] = {"keys": {}, "down": False, "calls": []}

    def handle(request: httpx.Request) -> httpx.Response:
        if state["down"]:
            raise httpx.ConnectError("down", request=request)
        state["calls"].append((request.method, request.url.path))
        assert request.headers.get("x-caller-app"), "内部接口要带 X-Caller-App"
        client_type, code = request.url.path.removesuffix("/credential").split("/")[-2:]
        if request.method == "PUT":
            key = {
                "client_type": client_type,
                "client_code": code,
                "name": json.loads(request.content)["name"],
                "status": "pending_models",
                "key": None,
                "models": [],
            }
            return httpx.Response(200, json=state["keys"].setdefault(code, key))
        if code not in state["keys"]:
            return httpx.Response(404, json={"code": "NOT_FOUND", "message": "not found"})
        return httpx.Response(200, json=state["keys"][code])

    reset_model_platform_cache()
    ModelPlatformClient.transport = httpx.MockTransport(handle)
    try:
        yield state
    finally:
        ModelPlatformClient.transport = None
        reset_model_platform_cache()


async def test_agent_key_is_created_pending_when_missing(platform: dict[str, Any]) -> None:
    key = await ModelPlatformClient(_SETTINGS).agent_key(AGENT, "代码评审助手")  # type: ignore[arg-type]
    assert key.status == "pending_models" and key.name == "代码评审助手"
    assert [c[0] for c in platform["calls"]] == ["GET", "PUT", "GET"]
    with pytest.raises(ModelNotAllowed, match="还没有分配模型"):
        ModelAdmission.admit_models(key, ["m1"])


async def test_platform_down_reuses_the_last_key(platform: dict[str, Any]) -> None:
    platform["keys"][AGENT] = {
        "client_type": "Agent",
        "client_code": AGENT,
        "name": "代码评审助手",
        "status": "active",
        "key": "sk-1",
        "models": [{"name": "m1", "display_name": "M1", "provider": "deepseek"}],
    }
    first = await ModelPlatformClient(_SETTINGS).agent_key(AGENT, "代码评审助手")  # type: ignore[arg-type]
    platform["down"] = True
    again = await ModelPlatformClient(_SETTINGS).agent_key(AGENT, "代码评审助手")  # type: ignore[arg-type]
    assert again == first and again.key == "sk-1"
    with pytest.raises(ModelPlatformUnavailable):
        await ModelPlatformClient(_SETTINGS).current_key("Service", "session-title")  # type: ignore[arg-type]


def test_admit_models_names_the_missing_models() -> None:
    key = ClientKey(
        client_type="Agent",
        client_code=AGENT,
        name="代码评审助手",
        status="active",
        key="sk-1",
        models=(PlatformModel(name="m1", display_name="M1", provider="deepseek"),),
    )
    ModelAdmission.admit_models(key, ["m1"])
    with pytest.raises(ModelNotAllowed, match="没有分配模型 m2"):
        ModelAdmission.admit_models(key, ["m1", "m2"])
    blocked = ClientKey(client_type="Agent", client_code=AGENT, name="x", status="blocked")
    with pytest.raises(ModelNotAllowed, match="已被停用"):
        ModelAdmission.admit_models(blocked, ["m1"])
