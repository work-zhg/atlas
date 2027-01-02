from __future__ import annotations

import json
from collections.abc import AsyncIterator, Iterator
from typing import Any
from uuid import UUID

import httpx
import pytest
from atlas_agent.api.app import create_app
from atlas_agent.db.session import get_sessionmaker
from atlas_agent.executor.compose import build_executor
from atlas_agent.ops.setup import SERVICE_CLIENT_CODE, SERVICE_CLIENT_NAME
from atlas_agent.providers.llm.model_platform import (
    ModelPlatformClient,
    reset_model_platform_cache,
)
from atlas_agent.services.service_models import reset_service_model_cache
from atlas_agent.settings import get_settings
from atlas_tenancy import TenantScope
from httpx import ASGITransport

from tests.fake_uc import AS_USER, TEST_TENANT
from tests.fakes import text_model
from tests.test_runs_api import wait_for_status

TITLE_TOKENS = 2048
GATEWAY = "http://gateway.test:8091"
CATALOG = [
    {
        "name": "m1",
        "display_name": "模型一",
        "provider": "deepseek",
        "protocol": "openai",
        "max_input_tokens": 131072,
        "max_output_tokens": 8192,
    },
    {
        "name": "m2",
        "display_name": "模型二",
        "provider": "anthropic",
        "protocol": "anthropic",
        "max_input_tokens": 200000,
        "max_output_tokens": 64000,
        "supports_vision": True,
    },
    {
        "name": "m-title",
        "display_name": "标题模型",
        "provider": "deepseek",
        "protocol": "openai",
        "params": [{"key": "thinking", "type": "enum", "choices": ["adaptive", "off"]}],
    },
    {"name": "m-old", "display_name": "没标协议的模型", "provider": "other"},
]


class FakePlatform:
    def __init__(self) -> None:
        self.keys: dict[tuple[str, str], dict[str, Any]] = {}
        self.calls: list[tuple[str, str, Any]] = []

    def assign(self, client_type: str, code: str, models: list[str], secret: str) -> None:
        key = self.keys.setdefault(
            (client_type, code),
            {"client_type": client_type, "client_code": code, "name": code},
        )
        key |= {
            "status": "active",
            "key": secret,
            "models": [m for m in CATALOG if m["name"] in models],
        }

    def handle(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content) if request.content else None
        self.calls.append((request.method, request.url.path, body))
        if request.url.path == "/api/v1/models":
            return httpx.Response(200, json=CATALOG)
        kind, code, *rest = request.url.path.removeprefix("/api/v1/keys/clients/").split("/")
        slot = (kind, code)
        if request.method in ("PUT", "PATCH"):
            key = self.keys.setdefault(
                slot,
                {
                    "client_type": slot[0],
                    "client_code": slot[1],
                    "status": "pending_models",
                    "key": None,
                    "models": [],
                },
            )
            key["name"] = body["name"]
            return httpx.Response(200, json={**key, "key": None})
        assert rest == ["credential"]
        if slot not in self.keys:
            return httpx.Response(404, json={"code": "NOT_FOUND", "message": "not found"})
        return httpx.Response(200, json=self.keys[slot])


@pytest.fixture
def platform(monkeypatch: pytest.MonkeyPatch) -> Iterator[FakePlatform]:
    fake = FakePlatform()
    get_settings.cache_clear()
    monkeypatch.setattr(get_settings(), "model_platform_url", "http://platform.test")
    monkeypatch.setattr(get_settings(), "model_gateway_url", GATEWAY)
    reset_model_platform_cache()
    reset_service_model_cache()
    ModelPlatformClient.transport = httpx.MockTransport(fake.handle)
    try:
        yield fake
    finally:
        ModelPlatformClient.transport = None
        reset_model_platform_cache()
        reset_service_model_cache()
        get_settings.cache_clear()


@pytest.fixture
def calls() -> list[dict[str, Any]]:
    return []


@pytest.fixture
async def client(
    platform: FakePlatform, calls: list[dict[str, Any]]
) -> AsyncIterator[httpx.AsyncClient]:
    def builder(spec: Any, entry: Any, endpoint: Any, **_: Any) -> Any:
        calls.append(
            {
                "spec": spec,
                "protocol": entry.protocol,
                "base_url": endpoint.base_url,
                "api_key": endpoint.api_key,
            }
        )
        return text_model("回答" if spec.max_output_tokens != TITLE_TOKENS else "生成的标题")

    app = create_app()
    app.state.executor = build_executor(get_sessionmaker(), get_settings(), model_builder=builder)
    async with httpx.AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test", headers=AS_USER
    ) as c:
        yield c


async def _agent(client: httpx.AsyncClient, model: str = "m1") -> dict[str, Any]:
    r = await client.post(
        "/v1/agents",
        json={
            "slug": "platform-test",
            "name": "平台测试",
            "spec": {"system_prompt": "p", "model": {"model": model}},
        },
    )
    assert r.status_code == 201, r.text
    return dict(r.json())


async def _run(client: httpx.AsyncClient, agent_id: str) -> dict[str, Any]:
    thread = (await client.post("/v1/threads", json={"agent_id": agent_id})).json()
    res = await client.post(
        f"/v1/threads/{thread['id']}/runs", json={"content": [{"type": "text", "text": "你好"}]}
    )
    assert res.status_code == 202, res.text
    await wait_for_status(client, res.json()["run_id"])
    run = (await client.get(f"/v1/runs/{res.json()['run_id']}")).json()
    return dict(run) | {"thread_id": thread["id"]}


async def test_creating_an_agent_creates_its_client_key(
    client: httpx.AsyncClient, platform: FakePlatform
) -> None:
    agent = await _agent(client)
    key = platform.keys[("Agent", agent["id"])]
    assert key["status"] == "pending_models" and key["name"] == "平台测试"

    renamed = await client.patch(f"/v1/agents/{agent['id']}", json={"name": "新名字"})
    assert renamed.status_code == 200, renamed.text
    assert platform.keys[("Agent", agent["id"])]["name"] == "新名字"


async def test_editor_lists_registered_models_until_assigned(
    client: httpx.AsyncClient, platform: FakePlatform
) -> None:
    fresh = (await client.get("/v1/models")).json()
    assert fresh["key"]["status"] == "none"
    assert [m["model"] for m in fresh["data"]] == ["m1", "m2", "m-title"]
    assert fresh["data"][0]["context_window"] == 131072
    assert [m["supports_vision"] for m in fresh["data"]] == [False, True, False]

    agent = await _agent(client)
    pending = (await client.get("/v1/models", params={"agent_id": agent["id"]})).json()
    assert pending["key"]["status"] == "pending_models"
    assert len(pending["data"]) == 3 and "还没有分配模型" in pending["key"]["notes"][0]

    platform.assign("Agent", agent["id"], ["m1"], "sk-agent")
    active = (await client.get("/v1/models", params={"agent_id": agent["id"]})).json()
    assert active["key"]["status"] == "active"
    assert [m["model"] for m in active["data"]] == ["m1"]
    assert active["data"][0]["is_available"] is True
    key = platform.keys[("Agent", agent["id"])]
    key["models"] = [{**m, "status": "unavailable"} for m in key["models"]]
    down = (await client.get("/v1/models", params={"agent_id": agent["id"]})).json()
    assert [(m["model"], m["is_available"]) for m in down["data"]] == [("m1", False)]


async def test_saving_checks_new_models_against_the_key(
    client: httpx.AsyncClient, platform: FakePlatform
) -> None:
    unknown = await client.post(
        "/v1/agents",
        json={
            "slug": "platform-unknown",
            "name": "未登记的模型",
            "spec": {"system_prompt": "p", "model": {"model": "nope"}},
        },
    )
    assert unknown.status_code == 400
    agent = await _agent(client)
    platform.assign("Agent", agent["id"], ["m1"], "sk-agent")
    outside = await client.patch(
        f"/v1/agents/{agent['id']}", json={"spec": {"system_prompt": "p", "model": {"model": "m2"}}}
    )
    assert outside.status_code == 400
    assert "m2" in outside.text


async def test_run_waits_for_assignment_then_calls_the_gateway_with_the_agent_key(
    client: httpx.AsyncClient, platform: FakePlatform, calls: list[dict[str, Any]]
) -> None:
    agent = await _agent(client)
    blocked = await _run(client, agent["id"])
    assert blocked["status"] == "failed"
    assert not [c for c in calls if c["spec"].max_output_tokens != TITLE_TOKENS], (
        "没分配模型就不该调模型"
    )

    platform.assign("Agent", agent["id"], ["m1"], "sk-agent")
    done = await _run(client, agent["id"])
    assert done["status"] == "succeeded", done
    main = [c for c in calls if c["spec"].max_output_tokens != TITLE_TOKENS]
    assert main and main[0]["base_url"] == GATEWAY and main[0]["api_key"] == "sk-agent"
    assert main[0]["protocol"] == "openai"


async def test_title_uses_the_configured_service_model(
    client: httpx.AsyncClient, platform: FakePlatform, calls: list[dict[str, Any]]
) -> None:
    early = await client.put(
        "/v1/service-models/title",
        json={"client_type": "Service", "client_code": "session-title", "model": "m-title"},
    )
    assert early.status_code == 400

    platform.assign("Service", "session-title", ["m-title"], "sk-title")
    ok = await client.put(
        "/v1/service-models/title",
        json={"client_type": "Service", "client_code": "session-title", "model": "m-title"},
    )
    assert ok.status_code == 200, ok.text
    assert ok.json()["ready"] is True

    agent = await _agent(client)
    platform.assign("Agent", agent["id"], ["m1"], "sk-agent")
    run = await _run(client, agent["id"])
    title_calls = [c for c in calls if c["api_key"] == "sk-title"]
    assert title_calls and title_calls[0]["spec"].max_output_tokens == TITLE_TOKENS
    assert title_calls[0]["spec"].model == "m-title"
    assert title_calls[0]["spec"].params == {"thinking": "off"}
    thread = (await client.get(f"/v1/threads/{run['thread_id']}")).json()
    assert thread["title"] == "生成的标题"

    listed = (await client.get("/v1/service-models")).json()
    assert {v["purpose"]: v["ready"] for v in listed} == {
        "title": True,
        "memory_backfill": False,
        "completion_check": False,
        "capability_select": False,
        "approval_judge": False,
    }


async def test_a_model_without_a_protocol_cannot_be_bound_to_a_purpose(
    client: httpx.AsyncClient, platform: FakePlatform
) -> None:
    platform.assign("Service", "session-title", ["m-old"], "sk-title")
    refused = await client.put(
        "/v1/service-models/title",
        json={"client_type": "Service", "client_code": "session-title", "model": "m-old"},
    )
    assert refused.status_code == 400
    assert "协议暂时不支持" in refused.text


async def test_model_calls_carry_the_session_header() -> None:
    from types import SimpleNamespace
    from uuid import uuid4

    from atlas_agent.executor.assembly import CapabilityAssembly
    from atlas_agent.executor.segment_data import Segment
    from atlas_engine.contracts.spec import AgentSpec, ModelSpec

    thread = SimpleNamespace(thread_uuid=uuid4(), agent_uuid=uuid4())
    segment = Segment(
        spec=AgentSpec(slug="s", name="s", system_prompt="p", model=ModelSpec(model="m")),
        input_content="hi",
        thread=thread,  # type: ignore[arg-type]
    )
    assembly = CapabilityAssembly(get_sessionmaker(), get_settings(), lambda *a, **k: None)
    resolved = await assembly.with_models(segment)
    assert resolved.models is not None
    assert resolved.models.endpoint.headers["X-Session-Id"] == str(thread.thread_uuid)


async def test_the_key_for_system_features_is_named_in_every_language(
    platform: FakePlatform,
) -> None:
    with TenantScope.enter(UUID(TEST_TENANT)):
        client = ModelPlatformClient(get_settings())
        await client.ensure("Service", SERVICE_CLIENT_CODE, SERVICE_CLIENT_NAME)
    [named] = [body for method, _, body in platform.calls if method == "PUT"]
    assert named["name"].startswith("Atlas 系统功能")
    assert named["translations"]["en-US"]["name"].startswith("Atlas system features")
