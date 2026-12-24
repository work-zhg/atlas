"""★ P2 完成标准（文档 §16）：智能体列表页与编辑器可跑真数据。

覆盖 §11.1 的全部路由，重点在两条语义：
  · 保存即产生新版本（§5.4）
  · 保存时就用 engine 的规则校验 spec（§3 D3），而不是等到 run
"""

from __future__ import annotations

from typing import Any

import httpx
import pytest
from atlas_agent.main import create_app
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


# ---------------------------------------------------------------------------
# 创建
# ---------------------------------------------------------------------------


async def test_create_agent_starts_at_version_1_draft(
    client: httpx.AsyncClient, clean_db: None
) -> None:
    r = await client.post("/v1/agents", json=payload())
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["version"] == 1
    assert body["status"] == "draft"
    assert body["model"] == "claude-opus-5"
    assert body["tool_count"] == 2
    assert body["subagent_count"] == 0


async def test_spec_defaults_come_from_the_backend(
    client: httpx.AsyncClient, clean_db: None
) -> None:
    """默认值只在后端一份（Demo 式代码排查 #1）：读出的 spec 补齐默认值，新建用的模板也由后端给。"""
    r = await client.post("/v1/agents", json=payload(spec={"model": {"model": "claude-opus-5"}}))
    body = r.json()
    assert body["spec"]["limits"]["max_steps"] == 40
    assert body["spec"]["compaction"]["summarizer_model"] == ""
    assert body["spec"]["approval"]["default_mode"] == "auto"

    templates = {t["id"]: t for t in (await client.get("/v1/agents/templates")).json()}
    assert list(templates) == ["blank", "general", "coder", "kbqa", "data"]
    # 模型留空：前端填这个企业能用的；不编模型名
    assert {t["spec"]["model"]["model"] for t in templates.values()} == {""}
    assert templates["blank"]["spec"]["tool_names"] == ["ask_user_question", "chart"]
    assert templates["coder"]["spec"]["kind"] == "cli"
    # 通用助手和新租户初始化是同一份（运营可改）
    from atlas_agent.ops.setup import GeneralAgentTemplate

    general = GeneralAgentTemplate()
    assert templates["general"]["name"] == general.name
    assert templates["general"]["spec"]["system_prompt"] == general.system_prompt
    assert templates["general"]["spec"]["knowledge"]["scope"] == "all_readable"


async def test_duplicate_slug_conflicts(client: httpx.AsyncClient, clean_db: None) -> None:
    await client.post("/v1/agents", json=payload())
    r = await client.post("/v1/agents", json=payload(name="另一个"))
    assert r.status_code == 409
    assert r.json()["error"]["kind"] == "slug_taken"


async def test_invalid_slug_rejected(client: httpx.AsyncClient, clean_db: None) -> None:
    r = await client.post("/v1/agents", json=payload(slug="Bad_Slug"))
    assert r.status_code == 422


# ---------------------------------------------------------------------------
# ★ 保存时就跑 engine 校验 —— 而不是等到某次 run 才 400
# ---------------------------------------------------------------------------


async def test_model_params_are_saved_whatever_the_model(
    client: httpx.AsyncClient, clean_db: None
) -> None:
    """参数按 key-value 保存，不按模型名拦：模型收不收由模型网关按登记的参数整理。"""
    ok = spec(model={"model": "claude-haiku-4-5", "params": {"effort": "low", "temperature": 0.2}})
    r = await client.post("/v1/agents", json=payload(slug="summarizer", spec=ok))
    assert r.status_code == 201, r.text
    saved = r.json()["spec"]["model"]
    assert saved["params"] == {"effort": "low", "temperature": 0.2}
    # 老格式的三个字段读成 params
    old = spec(model={"model": "claude-haiku-4-5", "thinking": "off", "effort": None})
    r = await client.post("/v1/agents", json=payload(slug="old-format", spec=old))
    assert r.status_code == 201, r.text
    assert r.json()["spec"]["model"]["params"] == {"thinking": "off"}
    # 值只能是标量
    bad = spec(model={"model": "m", "params": {"x": {"nested": 1}}})
    r = await client.post("/v1/agents", json=payload(slug="bad-params", spec=bad))
    assert r.status_code == 422


async def test_duplicate_subagent_names_rejected(client: httpx.AsyncClient, clean_db: None) -> None:
    sub = {
        "name": "research",
        "description": "d",
        "system_prompt": "p",
        "model": {"model": "claude-sonnet-5"},
    }
    bad = spec(subagents=[sub, dict(sub)])
    r = await client.post("/v1/agents", json=payload(spec=bad))
    assert r.status_code == 400
    assert r.json()["error"]["kind"] == "invalid_spec"


# ---------------------------------------------------------------------------
# ★ 保存即产生新版本（§5.4）
# ---------------------------------------------------------------------------


async def test_patch_spec_creates_new_version(client: httpx.AsyncClient, clean_db: None) -> None:
    created = (await client.post("/v1/agents", json=payload())).json()
    aid = created["id"]

    updated = spec(system_prompt="改过的提示词")
    r = await client.patch(f"/v1/agents/{aid}", json={"spec": updated})
    assert r.status_code == 200, r.text
    assert r.json()["version"] == 2
    assert r.json()["spec"]["system_prompt"] == "改过的提示词"

    versions = (await client.get(f"/v1/agents/{aid}/versions")).json()["data"]
    assert [v["version"] for v in versions] == [2, 1]
    # 旧版本内容原样保留 —— 历史 run 靠它解释
    old = (await client.get(f"/v1/agents/{aid}/versions/1")).json()
    assert old["spec"]["system_prompt"] == "你是一名资深数据分析师。"


async def test_patch_metadata_only_does_not_bump_version(
    client: httpx.AsyncClient, clean_db: None
) -> None:
    created = (await client.post("/v1/agents", json=payload())).json()
    aid = created["id"]
    r = await client.patch(f"/v1/agents/{aid}", json={"name": "新名字"})
    assert r.status_code == 200
    assert r.json()["name"] == "新名字"
    assert r.json()["version"] == 1  # 未改 spec 就不该产生新版本


async def test_patch_with_invalid_spec_does_not_create_version(
    client: httpx.AsyncClient, clean_db: None
) -> None:
    created = (await client.post("/v1/agents", json=payload())).json()
    aid = created["id"]
    sub = {"name": "research", "description": "d", "system_prompt": "p", "model": {"model": "m"}}
    bad = spec(subagents=[sub, dict(sub)])  # 子智能体重名
    assert (await client.patch(f"/v1/agents/{aid}", json={"spec": bad})).status_code == 400
    versions = (await client.get(f"/v1/agents/{aid}/versions")).json()["data"]
    assert len(versions) == 1  # 校验失败不留半截版本


# ---------------------------------------------------------------------------
# 列表 / 过滤
# ---------------------------------------------------------------------------


async def test_list_filters(client: httpx.AsyncClient, clean_db: None) -> None:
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


# ---------------------------------------------------------------------------
# 状态 / 删除
# ---------------------------------------------------------------------------


async def test_status_transition(client: httpx.AsyncClient, clean_db: None) -> None:
    aid = (await client.post("/v1/agents", json=payload())).json()["id"]
    r = await client.post(f"/v1/agents/{aid}/status", json={"status": "enabled"})
    assert r.status_code == 200
    assert r.json()["status"] == "enabled"


async def test_delete_archives_agent_and_its_threads(
    client: httpx.AsyncClient, clean_db: None
) -> None:
    """★ DELETE 是归档而非物理删除。

    物理删除会级联毁掉 agent_version，而 run.agent_version_id 正靠它解释历史（§5.4）；
    且 thread.agent_id 是 NOT NULL，有会话时物理删除直接违反外键。
    """
    aid = (await client.post("/v1/agents", json=payload())).json()["id"]
    tid = (await client.post("/v1/threads", json={"agent_id": aid})).json()["id"]

    r = await client.delete(f"/v1/agents/{aid}")
    assert r.status_code == 200
    assert r.json()["archived_threads"] == 1

    # agent 仍可读取（历史可解释），但已归档
    assert (await client.get(f"/v1/agents/{aid}")).json()["status"] == "archived"
    assert (await client.get(f"/v1/threads/{tid}")).json()["status"] == "archived"


async def test_get_missing_agent_404(client: httpx.AsyncClient, clean_db: None) -> None:
    r = await client.get("/v1/agents/00000000-0000-0000-0000-0000000000ff")
    assert r.status_code == 404
    assert r.json()["error"]["kind"] == "not_found"
