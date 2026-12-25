from __future__ import annotations

import httpx
import pytest
from atlas_agent.api.app import create_app
from httpx import ASGITransport

from tests.fake_model_platform import MODELS
from tests.fake_uc import AS_USER


@pytest.fixture
async def client() -> httpx.AsyncClient:
    app = create_app()
    transport = ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test", headers=AS_USER) as c:
        yield c


async def test_healthz(client: httpx.AsyncClient) -> None:
    resp = await client.get("/healthz")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


async def test_models_come_from_the_model_platform(client: httpx.AsyncClient) -> None:
    resp = await client.get("/v1/models")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert [m["model"] for m in body["data"]] == list(MODELS)
    assert body["gateway_reachable"] is True


async def test_model_metadata_matches_measured_values(client: httpx.AsyncClient) -> None:
    body = (await client.get("/v1/models")).json()
    by_id = {m["model"]: m for m in body["data"]}

    for model in ("claude-opus-5", "claude-sonnet-5", "claude-fable-5"):
        assert by_id[model]["context_window"] == 1_000_000, model
        assert by_id[model]["max_output_tokens"] == 128_000, model

    haiku = by_id["claude-haiku-4-5"]
    assert haiku["context_window"] == 200_000
    assert haiku["max_output_tokens"] == 64_000
    assert {p["key"] for p in haiku["params"]} >= {"thinking", "effort", "temperature"}
    assert next(p for p in haiku["params"] if p["key"] == "thinking")["choices"] == [
        "adaptive",
        "budget",
        "off",
    ]

    assert by_id["claude-opus-5"]["min_cacheable_tokens"] == 512
    assert by_id["claude-sonnet-5"]["min_cacheable_tokens"] == 1024
    assert haiku["min_cacheable_tokens"] == 4096


async def test_models_degrades_when_platform_unreachable(client: httpx.AsyncClient) -> None:
    from atlas_agent.providers.llm.model_platform import ModelPlatformClient

    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down", request=request)

    ModelPlatformClient.transport = httpx.MockTransport(down)
    resp = await client.get("/v1/models")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["gateway_reachable"] is False
    assert body["data"] == []
    assert body["key"]["notes"]


async def test_tools_catalog_availability(client: httpx.AsyncClient) -> None:
    body = (await client.get("/v1/tools")).json()
    by_name = {t["name"]: t for t in body["data"]}
    assert by_name["bash"]["available"] is False
    assert "SANDBOX_ENABLED" in by_name["bash"]["note"]
    assert "coding_task" not in by_name

    assert "web_search" not in by_name

    assert by_name["write_todos"]["available"] is True
    assert by_name["filesystem"]["available"] is True


async def test_tool_display_comes_from_the_registry(client: httpx.AsyncClient) -> None:
    from atlas_engine.runtime.tool_registry import BUILTIN_TOOLS

    tools = {t["name"]: t for t in (await client.get("/v1/tools")).json()["data"]}
    assert (tools["bash"]["icon"], tools["bash"]["display_name"]) == ("terminal", "执行命令")
    steps = (await client.get("/v1/tools/steps")).json()["steps"]
    assert steps["search"]["label"] == "查找文件" and steps["delete"]["icon"] == "trash"
    assert not {"ls", "glob", "grep"} & set(steps)
    for tool in BUILTIN_TOOLS:
        if tool.name != "task":
            assert set(tool.model_names()) <= set(steps), tool.name
