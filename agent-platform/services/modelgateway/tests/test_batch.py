from __future__ import annotations

import json
from collections.abc import Collection, Iterator
from contextlib import contextmanager
from typing import Any

import httpx
import mock_pg
import pytest
from atlas_modelgateway.db.session import get_engine, get_sessionmaker
from atlas_modelgateway.errors import Unavailable
from atlas_modelgateway.jobs import KeyRefresh
from atlas_modelgateway.keys import KeyService
from atlas_modelgateway.perms import DATA_CODE, SubjectModels, SubjectsCache, UCPermissions
from atlas_ucclient import UserCenterClient
from modelgw_testkit import ADMIN, ALICE, BOB, FakePermissions, as_app, as_user
from sqlalchemy import event

A = as_user(ADMIN)


async def _models(client: httpx.AsyncClient, names: list[str], visibility: str) -> list[str]:
    r = await client.get("/api/v1/accounts", headers=A)
    if r.json():
        account = r.json()[0]["id"]
    else:
        r = await client.post(
            "/api/v1/accounts",
            headers=A,
            json={
                "name": "公司账号",
                "provider": "deepseek",
                "endpoints": {"anthropic": "https://a.test/anthropic"},
                "secret": "sk-1",
            },
        )
        account = r.json()["id"]
    ids = []
    for name in names:
        body = {"name": name, "visibility": visibility, "routes": [{"account_id": account}]}
        r = await client.post("/api/v1/models", headers=A, json=body)
        assert r.status_code == 201, r.text
        ids.append(r.json()["id"])
    return ids


async def _agent(client: httpx.AsyncClient, code: str, name: str = "") -> None:
    r = await client.put(
        f"/api/v1/keys/clients/Agent/{code}", headers=as_app(), json={"name": name or code}
    )
    assert r.status_code == 200, r.text


async def _user_key(client: httpx.AsyncClient, uid: str, models: list[str]) -> dict[str, Any]:
    r = await client.post(
        "/api/v1/keys/me", headers=as_user(uid), json={"label": "脚本", "models": models}
    )
    assert r.status_code == 201, r.text
    return r.json()


class Count:
    sql = 0


@contextmanager
def counting() -> Iterator[Count]:
    count = Count()

    def one(*_: Any) -> None:
        count.sql += 1

    engine = get_engine().sync_engine
    event.listen(engine, "before_cursor_execute", one)
    try:
        yield count
    finally:
        event.remove(engine, "before_cursor_execute", one)


async def test_keys_are_paged_and_searched(client: httpx.AsyncClient) -> None:
    for i in range(5):
        await _agent(client, f"c{i}", f"客服 {i}" if i % 2 else f"100% {i}")

    async def names(query: str) -> tuple[list[str], int]:
        r = (await client.get(f"/api/v1/keys?key_type=client&{query}", headers=A)).json()
        return [k["name"] for k in r["data"]], r["total"]

    assert await names("limit=2") == (["100% 4", "客服 3"], 5)
    assert await names("limit=2&offset=4") == (["100% 0"], 5)
    assert await names("q=客服") == (["客服 3", "客服 1"], 2)
    assert (await names("q=100%25"))[1] == 3
    assert (await client.get("/api/v1/keys?limit=500", headers=A)).status_code == 422


async def test_cost_does_not_grow_with_models_and_keys(
    client: httpx.AsyncClient, perms: FakePermissions
) -> None:
    [private] = await _models(client, ["p1"], "private")
    grant = [{"subject_type": "user", "subject_id": uid} for uid in (ALICE, BOB)]

    async def cost() -> list[tuple[str, int, int]]:
        out = []
        [acl] = [
            a["id"]
            for a in (await client.get(f"/api/v1/models/{private}/grants", headers=A)).json()
            if a["subject_id"] == BOB
        ]
        for method, path, body in (
            ("GET", "/api/v1/models", None),
            ("GET", "/api/v1/keys?limit=100", None),
            ("DELETE", f"/api/v1/models/{private}/grants/{acl}", None),
            ("POST", f"/api/v1/models/{private}/grants", grant[1:]),
        ):
            asked = perms.calls
            with counting() as n:
                r = await client.request(method, path, headers=A, json=body)
            assert r.status_code < 300, r.text
            out.append((f"{method} {path[:15]}", perms.calls - asked, n.sql))
        return out

    r = await client.post(f"/api/v1/models/{private}/grants", headers=A, json=grant)
    assert r.status_code == 200, r.text
    mine = await _user_key(client, BOB, ["p1"])
    before = await cost()

    await _models(client, ["p2", "p3", "p4"], "private")
    for uid in (ALICE, ALICE, ADMIN, BOB):
        await _user_key(client, uid, ["p1"])
    after = await cost()
    assert after == before
    listed = (await client.get("/api/v1/models", headers=A)).json()
    assert {m["name"]: m["keys"] for m in listed} == {"p1": 5, "p2": 0, "p3": 0, "p4": 0}
    assert {g["subject_id"] for m in listed if m["name"] == "p1" for g in m["grants"]} == {
        ALICE,
        BOB,
    }
    [now] = [
        k
        for k in (await client.get("/api/v1/keys/me", headers=as_user(BOB))).json()
        if k["id"] == mine["id"]
    ]
    assert [m["state"] for m in now["models"]] == ["ok"]


async def test_refresh_job_asks_once_per_tenant(
    client: httpx.AsyncClient, app: Any, perms: FakePermissions, monkeypatch: pytest.MonkeyPatch
) -> None:
    from atlas_modelgateway import jobs

    [private] = await _models(client, ["p1"], "private")
    grant = [{"subject_type": "user", "subject_id": uid} for uid in (ALICE, BOB)]
    await client.post(f"/api/v1/models/{private}/grants", headers=A, json=grant)
    for uid in (ALICE, BOB, ADMIN):
        await _user_key(client, uid, ["p1"])
    job = KeyRefresh(get_sessionmaker(), perms, app.state.subjects, app.state.secrets)

    async def states() -> dict[str, str]:
        r = (await client.get("/api/v1/keys?key_type=user", headers=A)).json()["data"]
        return {k["name"]: k["models"][0]["state"] for k in r}

    before = await states()
    assert set(before.values()) == {"ok"}
    perms.acls["p1"] = [row for row in perms.acls["p1"] if row[3] != ALICE]
    perms.people[BOB]["status"] = "disabled"
    asked = perms.calls
    await job.execute(None, None)  # type: ignore[arg-type]
    assert perms.calls - asked == 2
    after = await states()
    assert after["管理员"] == "ok" and after["alice"] != "ok" and after["bob"] != "ok"
    perms.people[BOB]["status"] = "active"
    monkeypatch.setattr(jobs, "_REFRESH_BATCH", 1)
    await job.execute(None, None)  # type: ignore[arg-type]
    after = await states()
    assert after["bob"] == "ok" and after["alice"] != "ok"


async def test_cache_loads_only_missing_and_survives_outage() -> None:
    asked: list[list[str]] = []

    class Inner(FakePermissions):
        async def usable(self, subjects: Collection[str]) -> dict[str, SubjectModels]:
            asked.append(sorted(subjects))
            return await super().usable(subjects)

    perms = Inner()
    cache = SubjectsCache(perms, ttl_s=60, stale_max_s=600)
    await cache.usable("a")
    assert set(await cache.usable_many(["a", "b"])) == {"a", "b"}
    assert asked == [["a"], ["b"]]
    perms.down = True
    assert set(await cache.usable_many(["a", "b"], fresh=True)) == {"a", "b"}
    with pytest.raises(Unavailable):
        await cache.usable_many(["a", "c"], fresh=True)


U1 = "00000000-0000-7000-8000-0000000000a1"


async def test_client_speaks_the_batch_api() -> None:
    seen: list[tuple[str, dict[str, Any]]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        seen.append((request.url.path, body))
        if request.url.path.endswith("/accessible/batch"):
            mine = {"items": {"p1": "READ"}, "type_permission": "NONE"}
            every = {"items": {}, "type_permission": "OWNER"}
            users = {U1: {DATA_CODE: mine}, "admin": {DATA_CODE: every}}
            return httpx.Response(200, json={"users": users})
        if request.url.path.endswith("/users/batch"):
            return httpx.Response(200, json=[{"id": U1, "name": "一", "status": "active"}])
        return httpx.Response(200, json={"items": {i: [] for i in body["data_ids"]}})

    client = UserCenterClient(
        "http://uc", app_name="模型平台", transport=httpx.MockTransport(handler)
    )
    uc = UCPermissions(client)
    found = await uc.usable([U1, "admin", "gone"])
    assert found[U1].allows("p1") and not found[U1].allows("p2")
    assert found["admin"].allows("p2") and not found["gone"].allows("p1")
    assert await uc.users([U1, "gone"]) == {U1: {"id": U1, "name": "一", "status": "active"}}
    assert await uc.acl(["p1", "p2"]) == {"p1": [], "p2": []}
    assert [p for p, _ in seen] == [
        "/open/v1/data-permissions/accessible/batch",
        "/open/v1/users/batch",
        "/open/v1/data-permissions/acl/batch",
    ]


async def test_two_requests_for_the_key_of_one_client_get_the_same_key(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    await _agent(client, "a0")
    look, late = KeyService.client_key, [True]

    async def stale(self: KeyService, client_type: str, client_code: str) -> Any:
        return None if late and late.pop() else await look(self, client_type, client_code)

    monkeypatch.setattr(KeyService, "client_key", stale)
    await _agent(client, "a0")
    [row] = mock_pg.rows("gw_api_key")
    assert row["client_code"] == "a0"
