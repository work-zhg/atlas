from __future__ import annotations

import importlib
from typing import Any

import httpx
import mock_alembic
import mock_pg
import pytest
from atlas_mcpgateway.catalog.effects import EffectPolicy
from fake_upstreams import FakeMcp, FakeRest, jira
from gateway_testkit import (
    ADMIN,
    ALICE,
    CRM,
    add_service,
    apply_user_key,
    as_user,
    mcp_at,
    mcp_client,
    rest_at,
    start_draft,
)


@pytest.mark.parametrize(
    ("declared", "name", "effect"),
    [
        ("read", "delete_customer", "destructive"),
        ("write", "remove_member", "destructive"),
        ("write", "create_customer", "write"),
        ("read", "list_deleted_items", "read"),
        ("read", "get_customer", "read"),
        ("destructive", "archive", "destructive"),
    ],
)
def test_the_worse_of_what_is_declared_and_what_it_is_called(
    declared: Any, name: str, effect: str
) -> None:
    assert EffectPolicy.judge(declared, name) == effect
    assert EffectPolicy.default_on(EffectPolicy.judge(declared, name)) is (effect != "destructive")


async def _post(client: httpx.AsyncClient, path: str, body: Any = None) -> dict[str, Any]:
    r = await client.post(f"/api/v1/services/{path}", json=body, headers=as_user(ADMIN))
    assert r.status_code == 200, r.text
    return dict(r.json())


async def test_what_a_sync_brings_is_told_until_acknowledged(
    app: Any, client: httpx.AsyncClient, fake_mcp: FakeMcp, upstream_base: str
) -> None:
    svc = jira(fake_mcp)
    await add_service(
        client, mcp_at(upstream_base), name="jira", keep=["search_issues", "create_issue"]
    )
    await client.put("/api/v1/services/jira/scope", json={"everyone": True}, headers=as_user(ADMIN))
    quiet = {"added": 0, "added_off": 0, "changed": 0, "stopped": 0, "removed": 0}
    assert (await _post(client, "jira/refresh"))["manage"]["news"] == quiet

    svc.tool("add_comment", "评论", lambda a, _h: "ok")
    svc.tool("delete_issue", "删除问题", lambda a, _h: "ok")
    svc.tool(
        "search_issues", "搜索（改了说明）", lambda a, _h: "ok", annotations={"readOnlyHint": True}
    )
    svc.tool("create_issue", "新建", lambda a, _h: "ok", annotations={"destructiveHint": True})
    del svc.tools["broken"]
    seen = await _post(client, "jira/refresh")
    assert seen["manage"]["news"] == {
        "added": 2,
        "added_off": 1,
        "changed": 1,
        "stopped": 1,
        "removed": 1,
    }
    assert {t["name"]: (t["news"], t["status"]) for t in seen["tools"]} == {
        "add_comment": ("added", "active"),
        "delete_issue": ("added", "disabled"),
        "search_issues": ("changed", "active"),
        "create_issue": ("stopped", "disabled"),
    }
    member = (await client.get("/api/v1/services/jira", headers=as_user(ALICE))).json()
    assert {t["name"]: t["news"] for t in member["tools"]} == {
        "add_comment": None,
        "search_issues": None,
    }
    assert member["removed_tools"] == []

    done = await _post(client, "jira/acknowledge")
    assert done["manage"]["news"] == quiet and done["removed_tools"] == []
    await _post(client, "jira/tools/status", {"tools": ["create_issue"], "active": True})
    again = await _post(client, "jira/refresh")
    assert again["manage"]["news"] == quiet
    assert next(t for t in again["tools"] if t["name"] == "create_issue")["status"] == "active"


async def test_a_scene_goes_in_front_and_survives_the_sync(
    app: Any, client: httpx.AsyncClient, fake_mcp: FakeMcp, upstream_base: str
) -> None:
    svc = jira(fake_mcp)
    await add_service(client, mcp_at(upstream_base), name="jira", everyone=True)
    url = "/api/v1/services/jira/descriptions"
    scene, about = "用户问某个问题处理到哪一步时使用。", "公司的需求和缺陷都在这里"
    said = {"description": f"{about} ", "scenes": {"search_issues": f" {scene} "}}
    r = await client.put(url, json=said, headers=as_user(ADMIN))
    seen = {t["name"]: (t["scene"], t["description"]) for t in r.json()["tools"]}
    assert r.json()["description"] == about
    assert seen["search_issues"] == (scene, "用 JQL 搜索问题")
    assert seen["create_issue"][0] == ""
    only_about = await client.put(url, json={"description": ""}, headers=as_user(ADMIN))
    assert only_about.json()["description"] == ""
    assert next(t for t in only_about.json()["tools"] if t["name"] == "search_issues")["scene"]
    for body, status in (
        ({"scenes": {"search_issues": "长" * 301}}, 422),
        ({"scenes": {"nope": "一个"}}, 404),
    ):
        assert (await client.put(url, json=body, headers=as_user(ADMIN))).status_code == status
    assert (await client.put(url, json=said, headers=as_user(ALICE))).status_code == 403

    svc.tool(
        "search_issues",
        "新的说明",
        lambda a, _h: "ok",
        annotations={"readOnlyHint": True},
    )
    await _post(client, "jira/refresh")
    told = f"{scene}\n新的说明"
    key = await apply_user_key(client, ALICE)
    async with mcp_client(app, "jira", key["secret"]) as c:
        assert {t.name: t.description for t in await c.list_tools()}["search_issues"] == told
    [meta] = (await client.get("/internal/metadata")).json()["services"]
    assert {t["name"]: t["description"] for t in meta["tools"]}["search_issues"] == told


async def test_managers_try_tools_without_a_key(
    client: httpx.AsyncClient, fake_rest: FakeRest, upstream_base: str
) -> None:
    name = (await start_draft(client, rest_at(upstream_base)))["name"]

    async def tried(tool: str, **arguments: str) -> dict[str, Any]:
        return await _post(client, f"{name}/tools/{tool}/call", {"arguments": arguments})

    done = await tried("get_customer", id="C1")
    assert done["result"]["structuredContent"]["id"] == "C1" and done["error"] is None
    assert len(done["trace_id"]) == 32 and done["elapsed_ms"] >= 0
    assert "x-auth-uid" not in fake_rest.seen[-1][3]
    assert (await tried("get_customer"))["error"]["data"]["reason"] == "invalid_params"

    await tried("delete_customer", id="C1")
    assert fake_rest.seen[-1][0] == "DELETE", "没有启用的也能试"
    await client.patch(
        f"/api/v1/services/{name}", json={"pass_identity": True}, headers=as_user(ADMIN)
    )
    await tried("get_customer", id="C1")
    assert fake_rest.seen[-1][3]["x-auth-uid"] == ADMIN

    trials = [a for a in mock_pg.rows("mcp_audit") if a["action"] == "tool.try"]
    assert [
        (a["actor"], a["target"].partition("/")[2], a["detail"]["outcome"]) for a in trials
    ] == [
        (ADMIN, "get_customer", "ok"),
        (ADMIN, "get_customer", "invalid_params"),
        (ADMIN, "delete_customer", "tool_error"),
        (ADMIN, "get_customer", "ok"),
    ]
    assert "C1" not in str([a["detail"] for a in trials]), "参数不进记录"


async def test_changing_what_a_tool_does_follows_its_name(
    client: httpx.AsyncClient, upstream_base: str
) -> None:
    await add_service(client, rest_at(upstream_base), name="crm", keep=CRM)
    url = "/api/v1/services/crm/tools/"
    r = await client.patch(f"{url}delete_customer", json={"effect": "read"}, headers=as_user(ADMIN))
    assert r.json()["effect"] == "destructive"
    r = await client.patch(f"{url}get_customer", json={"effect": "write"}, headers=as_user(ADMIN))
    assert r.json()["effect"] == "write"
    off = {"tools": ["get_customer", "nope"], "active": False}
    r = await client.post(f"{url}status", json=off, headers=as_user(ADMIN))
    assert r.status_code == 404
    detail = (await client.get("/api/v1/services/crm", headers=as_user(ADMIN))).json()
    assert {t["name"] for t in detail["tools"] if t["status"] == "active"} == set(CRM)


def test_g0009_only_adds_and_leaves_the_switches_alone() -> None:
    module = importlib.import_module("atlas_mcpgateway.migrations.versions.g0009_connect")
    op = mock_alembic.run(module)
    written = [sql for sql, _ in op.statements]
    assert len(written) == 2 and all("SET effect = 'destructive' WHERE" in sql for sql in written)
    assert not any("status" in sql.partition("WHERE")[0] for sql in written)
    steps = op.steps("mcp_tool") + op.steps("mcp_service") + op.steps("mcp_api_key")
    assert not any(step.startswith("drop_column") for step in steps)
