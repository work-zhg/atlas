from __future__ import annotations

from typing import Any

import httpx
import pytest
from atlas_agent.api.app import create_app
from httpx import ASGITransport

from tests.fake_uc import AS_USER


@pytest.fixture
async def client() -> httpx.AsyncClient:
    transport = ASGITransport(app=create_app())
    async with httpx.AsyncClient(transport=transport, base_url="http://test", headers=AS_USER) as c:
        yield c


def spec(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "system_prompt": "你是一名资深数据分析师。",
        "model": {"model": "claude-opus-5"},
        "tool_names": ["write_todos", "filesystem"],
        "subagents": [],
    }
    base.update(overrides)
    return base


def payload(slug: str = "data-analyst", **overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "slug": slug,
        "name": "数据分析师",
        "description": "连接数仓执行 SQL。",
        "avatar_key": "analyst",
        "spec": spec(),
    }
    base.update(overrides)
    return base


async def test_create_agent_starts_at_version_1_draft(client: httpx.AsyncClient) -> None:
    r = await client.post("/v1/agents", json=payload())
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["version"] == 1
    assert body["status"] == "draft"
    assert body["model"] == "claude-opus-5"
    assert body["tool_count"] == 2
    assert body["subagent_count"] == 0


async def test_spec_defaults_come_from_the_backend(client: httpx.AsyncClient) -> None:
    r = await client.post("/v1/agents", json=payload(spec={"model": {"model": "claude-opus-5"}}))
    body = r.json()
    assert body["spec"]["limits"]["max_steps"] == 40
    assert body["spec"]["compaction"]["summarizer_model"] == ""
    assert body["spec"]["approval"]["default_mode"] == "auto"

    templates = {t["id"]: t for t in (await client.get("/v1/agents/templates")).json()}
    assert list(templates) == ["blank", "general", "coder", "kbqa", "data"]
    assert {t["spec"]["model"]["model"] for t in templates.values()} == {""}
    assert templates["blank"]["spec"]["tool_names"] == ["ask_user_question", "chart"]
    assert templates["coder"]["spec"]["kind"] == "cli"
    from atlas_agent.ops.setup import GeneralAgentTemplate

    general = GeneralAgentTemplate()
    assert templates["general"]["name"] == general.name
    assert templates["general"]["spec"]["system_prompt"] == general.system_prompt
    assert templates["general"]["spec"]["knowledge"]["scope"] == "all_readable"


async def test_duplicate_slug_conflicts(client: httpx.AsyncClient) -> None:
    await client.post("/v1/agents", json=payload())
    r = await client.post("/v1/agents", json=payload(name="另一个"))
    assert r.status_code == 409
    assert r.json()["code"] == "SLUG_TAKEN"


async def test_invalid_slug_rejected(client: httpx.AsyncClient) -> None:
    r = await client.post("/v1/agents", json=payload(slug="Bad_Slug"))
    assert r.status_code == 422


async def test_model_params_are_saved_whatever_the_model(client: httpx.AsyncClient) -> None:
    ok = spec(model={"model": "claude-haiku-4-5", "params": {"effort": "low", "temperature": 0.2}})
    r = await client.post("/v1/agents", json=payload(slug="summarizer", spec=ok))
    assert r.status_code == 201, r.text
    saved = r.json()["spec"]["model"]
    assert saved["params"] == {"effort": "low", "temperature": 0.2}
    old = spec(model={"model": "claude-haiku-4-5", "thinking": "off", "effort": None})
    r = await client.post("/v1/agents", json=payload(slug="old-format", spec=old))
    assert r.status_code == 201, r.text
    assert r.json()["spec"]["model"]["params"] == {"thinking": "off"}
    bad = spec(model={"model": "m", "params": {"x": {"nested": 1}}})
    r = await client.post("/v1/agents", json=payload(slug="bad-params", spec=bad))
    assert r.status_code == 422


async def test_duplicate_subagent_names_rejected(client: httpx.AsyncClient) -> None:
    sub = {
        "name": "research",
        "description": "d",
        "system_prompt": "p",
        "model": {"model": "claude-sonnet-5"},
    }
    bad = spec(subagents=[sub, dict(sub)])
    r = await client.post("/v1/agents", json=payload(spec=bad))
    assert r.status_code == 400
    assert r.json()["code"] == "INVALID_SPEC"


async def test_patch_spec_creates_new_version(client: httpx.AsyncClient) -> None:
    created = (await client.post("/v1/agents", json=payload())).json()
    aid = created["id"]

    updated = spec(system_prompt="改过的提示词")
    r = await client.patch(f"/v1/agents/{aid}", json={"spec": updated})
    assert r.status_code == 200, r.text
    assert r.json()["version"] == 2
    assert r.json()["spec"]["system_prompt"] == "改过的提示词"

    versions = (await client.get(f"/v1/agents/{aid}/versions")).json()["data"]
    assert [v["version"] for v in versions] == [2, 1]
    old = (await client.get(f"/v1/agents/{aid}/versions/1")).json()
    assert old["spec"]["system_prompt"] == "你是一名资深数据分析师。"


async def test_patch_metadata_only_does_not_bump_version(client: httpx.AsyncClient) -> None:
    created = (await client.post("/v1/agents", json=payload())).json()
    aid = created["id"]
    r = await client.patch(f"/v1/agents/{aid}", json={"name": "新名字"})
    assert r.status_code == 200
    assert r.json()["name"] == "新名字"
    assert r.json()["version"] == 1


async def test_patch_with_invalid_spec_does_not_create_version(client: httpx.AsyncClient) -> None:
    created = (await client.post("/v1/agents", json=payload())).json()
    aid = created["id"]
    sub = {"name": "research", "description": "d", "system_prompt": "p", "model": {"model": "m"}}
    bad = spec(subagents=[sub, dict(sub)])
    assert (await client.patch(f"/v1/agents/{aid}", json={"spec": bad})).status_code == 400
    versions = (await client.get(f"/v1/agents/{aid}/versions")).json()["data"]
    assert len(versions) == 1


async def test_list_filters(client: httpx.AsyncClient) -> None:
    await client.post("/v1/agents", json=payload())
    await client.post(
        "/v1/agents",
        json=payload(
            slug="doc-writer",
            name="文档撰写",
            description="生成中文文档",
            spec=spec(model={"model": "claude-sonnet-5"}),
        ),
    )

    all_ = (await client.get("/v1/agents")).json()["data"]
    slugs = {a["slug"] for a in all_}
    assert {"data-analyst", "doc-writer"} <= slugs

    by_model = (await client.get("/v1/agents", params={"model": "claude-opus-5"})).json()
    assert {a["slug"] for a in by_model["data"]} == {"data-analyst"}

    by_q = (await client.get("/v1/agents", params={"q": "文档"})).json()
    assert {a["slug"] for a in by_q["data"]} == {"doc-writer"}

    await client.post(f"/v1/agents/{all_[0]['id']}/status", json={"status": "enabled"})
    by_status = (await client.get("/v1/agents", params={"status": "enabled"})).json()
    assert {a["slug"] for a in by_status["data"]} == {all_[0]["slug"]}


async def test_status_transition(client: httpx.AsyncClient) -> None:
    aid = (await client.post("/v1/agents", json=payload())).json()["id"]
    r = await client.post(f"/v1/agents/{aid}/status", json={"status": "enabled"})
    assert r.status_code == 200
    assert r.json()["status"] == "enabled"


async def test_delete_archives_agent_and_its_threads(client: httpx.AsyncClient) -> None:
    aid = (await client.post("/v1/agents", json=payload())).json()["id"]
    tid = (await client.post("/v1/threads", json={"agent_id": aid})).json()["id"]

    r = await client.delete(f"/v1/agents/{aid}")
    assert r.status_code == 200
    assert r.json()["archived_threads"] == 1

    assert (await client.get(f"/v1/agents/{aid}")).json()["status"] == "archived"
    assert (await client.get(f"/v1/threads/{tid}")).json()["status"] == "archived"


async def test_get_missing_agent_404(client: httpx.AsyncClient) -> None:
    r = await client.get("/v1/agents/00000000-0000-0000-0000-0000000000ff")
    assert r.status_code == 404
    assert r.json()["code"] == "NOT_FOUND"
