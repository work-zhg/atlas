"""授权的数据对象（mcp_data_object）、目录事件，以及迁移 g0004 的回填。"""

from __future__ import annotations

import importlib
from uuid import uuid4

import httpx
import mock_alembic
import mock_pg
from atlas_mcpgateway.access.usercenter import DATA_SERVER, DATA_TOOL, key_access_from
from fake_upstreams import REST_KEY, FakeMcp
from gateway_testkit import ADMIN, ALICE, FakePermissions, apply_user_key, as_user, grant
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
    access = key_access_from({"crm"}, {"jira/search", "jira/create", "crm2/x", "broken"})
    assert access.allows("crm", "anything")
    assert access.allows("jira", "search") and not access.allows("jira", "delete")
    assert access.tools_of("jira") == {"search", "create"}
    # 服务名是另一个服务名的前缀时不串（原来按「服务名/」前缀匹配）
    assert not access.touches("crm2/") and access.touches("crm2")
    assert not access.touches("cr")


async def test_tool_objects_follow_grants_and_tool_deletion(
    client: httpx.AsyncClient, perms: FakePermissions, upstream_base: str
) -> None:
    assert (await _crm(client, upstream_base)).status_code == 201
    # 登记服务时授权在用户中心登记 McpServer，并记下
    assert _objects() == {(DATA_SERVER, "crm")}

    key = await apply_user_key(client, ALICE)
    assert (await grant(client, "crm", key["id"], "tools", ["get_customer"])).status_code == 200
    assert _objects() == {(DATA_SERVER, "crm"), (DATA_TOOL, "crm/get_customer")}
    assert perms.readers(DATA_TOOL, "crm/get_customer") == {key["subject_uid"]}
    grants = (await client.get("/api/v1/services/crm/grants", headers=as_user(ADMIN))).json()
    assert [(g["key"]["id"], g["scope"], g["tools"]) for g in grants["keys"]] == [
        (key["id"], "tools", ["get_customer"])
    ]

    # 删工具 → 目录发 tools_removed → 授权删掉用户中心里的对象和登记记录
    r = await client.delete("/api/v1/services/crm/tools/get_customer", headers=as_user(ADMIN))
    assert r.status_code == 200, r.text
    assert _objects() == {(DATA_SERVER, "crm")}
    assert (DATA_TOOL, "crm/get_customer") not in perms.objects


async def test_mcp_refresh_drops_objects_of_removed_tools(
    client: httpx.AsyncClient, perms: FakePermissions, fake_mcp: FakeMcp, upstream_base: str
) -> None:
    svc = _jira(fake_mcp)
    assert (await _create_mcp(client, upstream_base)).status_code == 201
    key = await apply_user_key(client, ALICE)
    assert (await grant(client, "jira", key["id"], "tools", ["broken"])).status_code == 200
    assert (DATA_TOOL, "jira/broken") in _objects()

    del svc.tools["broken"]
    r = await client.post("/api/v1/services/jira/refresh", headers=as_user(ADMIN))
    assert r.status_code == 200, r.text
    assert _objects() == {(DATA_SERVER, "jira")}
    assert (DATA_TOOL, "jira/broken") not in perms.objects


async def test_register_rolls_back_when_user_center_fails(
    client: httpx.AsyncClient, perms: FakePermissions, upstream_base: str
) -> None:
    """目录事件在同一个事务里同步分发：用户中心登记失败，服务就登记不上。"""
    perms.down = True
    assert (await _crm(client, upstream_base)).status_code == 503
    perms.down = False
    r = await client.get("/api/v1/services/crm", headers=as_user(ADMIN))
    assert r.status_code == 404
    assert _objects() == set()
    # 用户中心恢复后照常登记
    assert (await _crm(client, upstream_base)).status_code == 201


def test_g0004_backfills_data_objects() -> None:
    """g0003 → g0004：每个服务一条 McpServer，uc_registered 的工具各一条 McpTool。"""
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
    # 登记完才删旧列
    assert op.steps("mcp_tool")[-1] == "drop_column uc_registered"
