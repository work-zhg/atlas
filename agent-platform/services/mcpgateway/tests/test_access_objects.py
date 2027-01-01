from __future__ import annotations

import importlib
from uuid import uuid4

import httpx
import mock_alembic
import mock_pg
from atlas_mcpgateway.access.key_access import KeyAccess
from atlas_mcpgateway.access.usercenter import DATA_SERVER, DATA_TOOL, tools_by_service
from fake_upstreams import REST_KEY, FakeMcp
from gateway_testkit import ADMIN, ALICE, BOB, FakePermissions, apply_user_key, as_user, grant
from test_mcp_grpc import _create_mcp, _jira


async def _crm(client: httpx.AsyncClient, base: str) -> httpx.Response:
    body = {
        "kind": "rest",
        "name": "crm",
        "connection": {"base_url": f"{base}/rest/api", "spec_url": f"{base}/rest/openapi.json"},
        "credential": {"type": "apikey", "where": "header", "key": "X-Api-Key", "secret": REST_KEY},
        "selected": ["GET /customers/{id}", "GET /customers"],
    }
    return await client.post("/api/v1/services", json=body, headers=as_user(ADMIN))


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


async def _grants(client: httpx.AsyncClient, service: str) -> list[tuple[str, str, list[str]]]:
    body = (await client.get(f"/api/v1/services/{service}/grants", headers=as_user(ADMIN))).json()
    return [(g["key"]["id"], g["scope"], g["tools"]) for g in body["keys"]]


async def test_deleted_tools_leave_the_scopes_and_do_not_come_back(
    client: httpx.AsyncClient, perms: FakePermissions, upstream_base: str
) -> None:
    assert (await _crm(client, upstream_base)).status_code == 201
    some, every = await apply_user_key(client, ALICE), await apply_user_key(client, BOB)
    tools = ["get_customer", "search_customers"]
    assert (await grant(client, "crm", some["id"], "tools", tools)).status_code == 200
    assert (await grant(client, "crm", every["id"], "all")).status_code == 200
    assert _objects() == {(DATA_SERVER, "crm")}, "范围不再登记到用户中心"

    r = await client.delete("/api/v1/services/crm/tools/get_customer", headers=as_user(ADMIN))
    assert r.status_code == 200, r.text
    left = [(some["id"], "tools", ["search_customers"]), (every["id"], "all", [])]
    assert sorted(await _grants(client, "crm")) == sorted(left)

    again = {"selected": ["GET /customers/{id}"]}
    r = await client.post("/api/v1/services/crm/import", json=again, headers=as_user(ADMIN))
    assert r.json() == ["get_customer"]
    assert sorted(await _grants(client, "crm")) == sorted(left)


async def test_mcp_refresh_drops_removed_tools_from_scopes(
    client: httpx.AsyncClient, perms: FakePermissions, fake_mcp: FakeMcp, upstream_base: str
) -> None:
    svc = _jira(fake_mcp)
    assert (await _create_mcp(client, upstream_base)).status_code == 201
    key = await apply_user_key(client, ALICE)
    assert (await grant(client, "jira", key["id"], "tools", ["broken"])).status_code == 200

    del svc.tools["broken"]
    r = await client.post("/api/v1/services/jira/refresh", headers=as_user(ADMIN))
    assert r.status_code == 200, r.text
    assert await _grants(client, "jira") == []


async def test_register_rolls_back_when_user_center_fails(
    client: httpx.AsyncClient, perms: FakePermissions, upstream_base: str
) -> None:
    perms.down = True
    assert (await _crm(client, upstream_base)).status_code == 503
    perms.down = False
    r = await client.get("/api/v1/services/crm", headers=as_user(ADMIN))
    assert r.status_code == 404
    assert _objects() == set()
    assert (await _crm(client, upstream_base)).status_code == 201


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
