from __future__ import annotations

from typing import Any
from uuid import UUID

import httpx
import mock_pg
import pytest
from atlas_mcpgateway.__main__ import MoveReport, move_keys, retire_stand_ins
from atlas_mcpgateway.access.usercenter import DATA_SERVER, DATA_TOOL
from atlas_mcpgateway.db.models import ApiKey, McpDataObject, McpService
from atlas_mcpgateway.db.session import get_sessionmaker
from atlas_tenancy import TenantScope
from atlas_ucclient import HeldData
from fake_upstreams import REST_KEY
from gateway_testkit import (
    ADMIN,
    ALICE,
    ATLAS,
    ROBOT,
    TEST_TENANT,
    FakePermissions,
    agent_key,
    apply_user_key,
    as_user,
    grant,
    mcp_client,
)
from sqlalchemy import select, update

GET, SEARCH = "get_customer", "search_customers"


@pytest.fixture(autouse=True)
async def _crm(client: httpx.AsyncClient, upstream_base: str) -> None:
    body = {
        "kind": "rest",
        "name": "crm",
        "connection": {
            "base_url": f"{upstream_base}/rest/api",
            "spec_url": f"{upstream_base}/rest/openapi.json",
        },
        "credential": {"type": "apikey", "where": "header", "key": "X-Api-Key", "secret": REST_KEY},
        "selected": ["GET /customers/{id}", "GET /customers", "POST /tickets"],
    }
    for name in ("crm", "erp"):
        r = await client.post(
            "/api/v1/services", json={**body, "name": name}, headers=as_user(ADMIN)
        )
        assert r.status_code == 201, r.text


async def _as_before(
    perms: FakePermissions,
    key_id: str,
    *,
    servers: tuple[str, ...] = (),
    tools: tuple[str, ...] = (),
) -> str:
    stand_in = perms.add_stand_in(key_id)
    for name in servers:
        perms.give(DATA_SERVER, name, stand_in)
    for data_id in tools:
        perms.give(DATA_TOOL, data_id, stand_in)
    with TenantScope.enter(UUID(TEST_TENANT)):
        async with get_sessionmaker()() as session:
            await session.execute(
                update(ApiKey)
                .where(ApiKey.uuid == UUID(key_id))
                .values(moved=False, client_uid=None, subject_uid=UUID(stand_in))
            )
            services = {s.name: s.uuid for s in await session.scalars(select(McpService))}
            registered = {o.data_id for o in await session.scalars(select(McpDataObject))}
            session.add_all(
                McpDataObject(data_code=DATA_TOOL, data_id=i, service_uuid=services[name])
                for i in tools
                if (name := i.partition("/")[0]) in services and i not in registered
            )
            await session.commit()
    return stand_in


async def _scopes(client: httpx.AsyncClient, key_id: str) -> dict[str, tuple[str, list[str]]]:
    r = await client.get(f"/api/v1/keys/{key_id}/grants", headers=as_user(ADMIN))
    return {g["service"]: (g["scope"], g["tools"]) for g in r.json()}


async def _bind(client: httpx.AsyncClient, **holders: str) -> dict[str, Any]:
    body = {"client_type": "Agent", "holders": holders}
    r = await client.put("/internal/client-keys/holders", json=body, headers=ATLAS)
    assert r.status_code == 200, r.text
    return dict(r.json())


async def _tools(app: Any, service: str, secret: str) -> set[str]:
    async with mcp_client(app, service, secret) as c:
        return {t.name for t in await c.list_tools()}


async def test_old_keys_work_the_same_before_and_after_the_move(
    app: Any, client: httpx.AsyncClient, perms: FakePermissions
) -> None:
    alice, robot = await apply_user_key(client, ALICE), await agent_key(client, "agt_1")
    await _as_before(perms, alice["id"], servers=("erp",), tools=(f"crm/{GET}", f"crm/{SEARCH}"))
    await _as_before(perms, robot["key_uid"], tools=(f"crm/{SEARCH}",))
    mine = {"crm": ("tools", [GET, SEARCH]), "erp": ("all", [])}

    async def look() -> tuple[Any, ...]:
        shown = (await client.get("/api/v1/services/crm/grants", headers=as_user(ADMIN))).json()
        return (
            await _scopes(client, alice["id"]),
            {g["key"]["id"]: g["tools"] for g in shown["keys"]},
            await _tools(app, "crm", alice["secret"]),
            await _tools(app, "crm", robot["key"]),
            len(await _tools(app, "erp", alice["secret"])),
        )

    before = await look()
    assert before == (
        mine,
        {alice["id"]: [GET, SEARCH], robot["key_uid"]: [SEARCH]},
        {GET, SEARCH},
        {SEARCH},
        3,
    )
    assert await _bind(client, agt_1=ROBOT, agt_2=ROBOT) == {
        "bound": 1,
        "without_key": ["agt_2"],
        "bound_to_other": [],
    }
    assert await move_keys(perms) == MoveReport(total=2)
    assert await look() == before
    assert all(row["moved"] for row in mock_pg.rows("mcp_api_key"))
    assert {a["action"] for a in mock_pg.rows("mcp_audit")} >= {"key.move", "key.bind"}
    assert await move_keys(perms) == MoveReport()

    perms.objects = {k: v for k, v in perms.objects.items() if k[0] == DATA_SERVER}
    assert (await look())[0] == mine, "搬完以后不再看用户中心那份"


async def test_a_suspended_company_moves_too(
    client: httpx.AsyncClient, perms: FakePermissions
) -> None:
    alice = await apply_user_key(client, ALICE)
    await _as_before(perms, alice["id"], servers=("crm",))
    perms.companies_off.add(TEST_TENANT)
    assert await move_keys(perms) == MoveReport(total=1)
    perms.companies_off.clear()
    assert await _scopes(client, alice["id"]) == {"crm": ("all", [])}


async def test_what_no_longer_exists_is_left_out_and_named(
    client: httpx.AsyncClient, perms: FakePermissions
) -> None:
    alice = await apply_user_key(client, ALICE)
    await _as_before(perms, alice["id"], servers=("gone",), tools=(f"crm/{GET}", "crm/old"))
    report = await move_keys(perms)
    assert report.left == {} and list(report.skipped.values()) == [("crm/old", "gone")]
    assert await _scopes(client, alice["id"]) == {"crm": ("tools", [GET])}


async def test_a_key_that_cannot_be_moved_stays_as_it_was(
    app: Any, client: httpx.AsyncClient, perms: FakePermissions, monkeypatch: pytest.MonkeyPatch
) -> None:
    alice, robot = await apply_user_key(client, ALICE), await agent_key(client, "agt_1")
    await _as_before(perms, alice["id"], servers=("crm",))
    await _as_before(perms, robot["key_uid"], servers=("crm",))

    read = perms.stand_in_grants

    async def changing(uids: Any) -> Any:
        found = await read(uids)
        for uid in uids:
            perms.give(DATA_SERVER, "erp", uid)
        return found

    monkeypatch.setattr(perms, "stand_in_grants", changing)
    report = await move_keys(perms)
    reasons = {label.partition("（")[0]: why for label, why in report.left.items()}
    assert (report.total, reasons) == (
        2,
        {
            "alice": "Key「alice」的授权刚刚有变动，这次没有搬，请再试一次",
            "agt_1": "Key「agt_1」还没有绑定智能体的数字员工，暂时不能改授权",
        },
    )
    assert mock_pg.rows("mcp_key_scope") == []
    assert len(await _tools(app, "crm", robot["key"])) == 3
    assert len(await _tools(app, "crm", alice["secret"])) == 3


async def test_changing_an_old_key_moves_it_first(
    client: httpx.AsyncClient, perms: FakePermissions
) -> None:
    robot = (await agent_key(client, "agt_1"))["key_uid"]
    await _as_before(perms, robot, servers=("erp",), tools=(f"crm/{GET}",))
    r = await grant(client, "crm", robot, "all")
    assert r.status_code == 409 and "还没有绑定" in r.json()["message"]

    await _bind(client, agt_1=ROBOT)
    r = await grant(client, "crm", robot, "tools", [SEARCH])
    assert r.status_code == 200, r.text
    assert await _scopes(client, robot) == {"crm": ("tools", [SEARCH]), "erp": ("all", [])}
    assert await move_keys(perms) == MoveReport()
    assert await _bind(client, agt_1=ALICE) == {
        "bound": 0,
        "without_key": [],
        "bound_to_other": ["agt_1"],
    }


async def test_an_old_key_of_someone_disabled_stops_at_once(
    app: Any, client: httpx.AsyncClient, perms: FakePermissions
) -> None:
    alice = await apply_user_key(client, ALICE)
    await _as_before(perms, alice["id"], servers=("crm",))
    perms.accounts[ALICE]["status"] = "disabled"
    with pytest.raises(Exception, match="绑定的账号已停用"):
        await _tools(app, "crm", alice["secret"])


async def test_stand_ins_are_retired_only_when_told_and_everything_is_moved(
    app: Any,
    client: httpx.AsyncClient,
    perms: FakePermissions,
    capsys: pytest.CaptureFixture[str],
) -> None:
    alice, robot = await apply_user_key(client, ALICE), await agent_key(client, "agt_1")
    mine = await _as_before(perms, alice["id"], tools=(f"crm/{GET}",))
    its = await _as_before(perms, robot["key_uid"], servers=("crm",))
    orphan = perms.add_stand_in("deleted-key")
    perms.elsewhere[its] = [
        HeldData(
            app="atlas",
            data_code="AtlasKnowledgeBase",
            data_id="kb-1",
            data_name="产品手册",
            permission="READ",
        )
    ]
    everyone = {mine, its, orphan}

    assert await retire_stand_ins(perms, confirmed=True) == 1
    assert "还有 2 把 Key 没搬" in capsys.readouterr().out
    assert set(perms.stand_in_rows) == everyone

    await _bind(client, agt_1=ROBOT)
    await move_keys(perms)
    capsys.readouterr()
    assert await retire_stand_ins(perms, confirmed=False) == 0
    out = capsys.readouterr().out
    assert "3 个" in out and "产品手册" in out and "--yes" in out
    assert set(perms.stand_in_rows) == everyone

    perms.git_open.add(mine)
    assert await retire_stand_ins(perms, confirmed=True) == 1
    assert set(perms.stand_in_rows) == {mine}
    assert {str(r["subject_uid"]) for r in mock_pg.rows("mcp_api_key")} == {mine, "None"}
    assert DATA_TOOL not in {code for code, _ in perms.objects}
    assert {r["data_code"] for r in mock_pg.rows("mcp_data_object")} == {DATA_SERVER}

    perms.git_open.clear()
    assert await retire_stand_ins(perms, confirmed=True) == 0
    assert perms.stand_in_rows == {}
    assert await _tools(app, "crm", alice["secret"]) == {GET}
    assert len(await _tools(app, "crm", robot["key"])) == 3
