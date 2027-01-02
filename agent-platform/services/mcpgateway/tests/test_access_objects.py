from __future__ import annotations

import importlib
from typing import Any
from uuid import uuid4

import httpx
import mock_alembic
import mock_pg
from atlas_mcpgateway.access.key_access import KeyAccess
from atlas_mcpgateway.access.usercenter import DATA_SERVER, DATA_TOOL, tools_by_service
from atlas_mcpgateway.errors import Unavailable
from fake_upstreams import FakeMcp, jira
from gateway_testkit import (
    ADMIN,
    ALICE,
    BOB,
    FakePermissions,
    add_service,
    apply_user_key,
    as_user,
    grant,
    mcp_at,
    mcp_client,
    members_of,
    rest_at,
    start_draft,
)


async def _crm(client: httpx.AsyncClient, base: str) -> None:
    await add_service(client, rest_at(base), name="crm", keep=["get_customer", "search_customers"])


def _objects() -> set[tuple[str, str]]:
    return {(r["data_code"], r["data_id"]) for r in mock_pg.rows("mcp_data_object")}


def test_key_access_groups_tools_by_service() -> None:
    tools = {"jira/search", "jira/create", "crm/get", "crm2/x", "broken"}
    access = KeyAccess.of(tools_by_service({"crm"}, tools))
    assert access.allows("crm", "anything")
    assert access.allows("jira", "search") and not access.allows("jira", "delete")
    assert access.tools_of("jira") == {"search", "create"}
    assert not access.touches("crm2/") and access.touches("crm2")
    assert not access.touches("cr") and not access.touches("broken")


async def test_deleted_tools_leave_the_scopes_and_do_not_come_back(
    client: httpx.AsyncClient, perms: FakePermissions, upstream_base: str
) -> None:
    await _crm(client, upstream_base)
    await grant(client, "crm", ALICE, ["get_customer", "search_customers"])
    await grant(client, "crm", BOB)
    assert _objects() == {(DATA_SERVER, "crm")}, "范围不再登记到用户中心"

    r = await client.delete("/api/v1/services/crm/tools/get_customer", headers=as_user(ADMIN))
    assert r.status_code == 200, r.text
    left = {ALICE: ["search_customers"], BOB: None}
    assert await members_of(client, "crm") == left

    again = {"selected": ["GET /customers/{id}"]}
    r = await client.post("/api/v1/services/crm/import", json=again, headers=as_user(ADMIN))
    assert "get_customer" in {t["name"] for t in r.json()["tools"]}
    assert await members_of(client, "crm") == left


async def test_a_tool_the_service_takes_away_keeps_its_settings(
    app: Any,
    client: httpx.AsyncClient,
    fake_mcp: FakeMcp,
    upstream_base: str,
) -> None:
    svc = jira(fake_mcp)
    await add_service(client, mcp_at(upstream_base), name="jira")
    key = await apply_user_key(client, ALICE)
    await grant(client, "jira", ALICE, ["broken", "create_issue"])
    off = {"tools": ["search_issues"], "active": False}
    await client.post("/api/v1/services/jira/tools/status", json=off, headers=as_user(ADMIN))

    async def refresh() -> dict[str, Any]:
        r = await client.post("/api/v1/services/jira/refresh", headers=as_user(ADMIN))
        assert r.status_code == 200, r.text
        return dict(r.json())

    async def usable() -> set[str]:
        async with mcp_client(app, "jira", key["secret"]) as c:
            return {t.name for t in await c.list_tools()}

    gone = {name: svc.tools.pop(name) for name in ("broken", "search_issues")}
    seen = await refresh()
    assert seen["removed_tools"] == ["broken", "search_issues"]
    assert await usable() == {"create_issue"}
    assert await members_of(client, "jira") == {ALICE: ["broken", "create_issue"]}

    svc.tools |= gone
    back = {t["name"]: (t["status"], t["news"]) for t in (await refresh())["tools"]}
    assert back["broken"] == ("active", None) and back["search_issues"] == ("disabled", None)
    assert await usable() == {"broken", "create_issue"}


async def test_enabling_rolls_back_when_user_center_fails(
    client: httpx.AsyncClient, perms: FakePermissions, upstream_base: str
) -> None:
    draft = (await start_draft(client, rest_at(upstream_base)))["name"]
    scope = {"everyone": True}
    await client.put(f"/api/v1/services/{draft}/scope", json=scope, headers=as_user(ADMIN))

    async def enable() -> int:
        r = await client.post(f"/api/v1/services/{draft}/enable", headers=as_user(ADMIN))
        return r.status_code

    register = perms.register
    perms.register = _down  # type: ignore[method-assign]
    assert await enable() == 503
    perms.register = register  # type: ignore[method-assign]
    r = await client.get(f"/api/v1/services/{draft}", headers=as_user(ADMIN))
    assert r.json()["status"] == "draft" and _objects() == set()
    assert await enable() == 200
    assert _objects() == {(DATA_SERVER, draft)}


async def _down(*_: Any) -> None:
    raise Unavailable("用户中心暂不可用", code="AUTHZ_UNAVAILABLE")


def test_g0004_backfills_data_objects() -> None:
    module = importlib.import_module("atlas_mcpgateway.migrations.versions.g0004_data_objects")
    tenant, svc = uuid4(), uuid4()
    op = mock_alembic.run(
        module,
        answers={
            "FROM mcp_service": [{"uuid": svc, "tenant_uuid": tenant, "name": "jira"}],
            "FROM mcp_tool t": [
                {"tenant_uuid": tenant, "service_uuid": svc, "tool": "search", "service": "jira"}
            ],
        },
    )
    tools = next(sql for sql, _ in op.statements if "FROM mcp_tool t" in sql)
    assert "WHERE t.uc_registered" in tools
    rows = next(params for sql, params in op.statements if sql.startswith("INSERT"))
    assert {(r["tenant"], r["code"], r["data_id"], r["service"]) for r in rows} == {
        (tenant, DATA_SERVER, "jira", svc),
        (tenant, DATA_TOOL, "jira/search", svc),
    }
    assert op.steps("mcp_tool")[-1] == "drop_column uc_registered"


def test_g0008_only_adds_so_the_old_version_keeps_working() -> None:
    module = importlib.import_module("atlas_mcpgateway.migrations.versions.g0008_key_scope")
    op = mock_alembic.run(module)
    assert op.steps("mcp_api_key") == [
        "add_column client_uid",
        "add_column moved",
        "alter_column subject_uid",
    ]
    assert op.statements == [], "搬数据要读用户中心，由 move-keys 做"
