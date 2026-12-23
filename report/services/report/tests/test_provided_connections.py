"""平台提供的连接：由平台的系统签名登记、撤销；企业看不到地址和账号，改不了、删不掉；企业自己填
同一个地址仍然被拒。"""

from __future__ import annotations

import json
from dataclasses import replace
from typing import Any
from uuid import UUID, uuid4

import httpx
import pytest
from atlas_opsapi import sign
from conftest import DW_DB, OPS_KEY, PROVIDER_KEY, RO_PASSWORD, Env
from fakes import OTHER_TENANT, TENANT
from sqlalchemy import text

BODY = {
    "kind": "postgresql",
    "name": "平台数据",
    "host": "dw.test",
    "port": 5433,
    "database": DW_DB,
    "schema": "publish",
    "account": "report_ro",
    "password": RO_PASSWORD,
}


async def call(
    env: Env,
    method: str,
    body: dict[str, Any] | None = None,
    *,
    tenant: UUID = TENANT,
    provider: str = "dataplatform",
    key: str = PROVIDER_KEY,
) -> httpx.Response:
    path = f"/ops/v1/tenants/{tenant}/provided-connections/{provider}"
    raw = json.dumps(body).encode() if body is not None else b""
    headers = sign(key.encode(), method, path, raw)
    if raw:
        headers["Content-Type"] = "application/json"
    return await env.http.request(method, path, content=raw, headers=headers)


@pytest.fixture
def inside(env: Env) -> Env:
    """分析库在平台自己的网络里（本机这一段也算进去）：企业填不了，平台登记的可以。"""
    source = env.rp.params
    source.fixed = replace(
        source.fixed, denied_networks=(*source.fixed.denied_networks, "127.0.0.0/8")
    )
    return env


async def test_register_use_and_revoke(inside: Env) -> None:
    env = inside
    r = await call(env, "PUT", BODY)
    assert r.status_code == 200, r.text
    conn_uuid = r.json()["uuid"]

    # 企业自己填同一个地址：还是不行
    mine = {**BODY, "name": "自己填的"}
    r = await env.http.post("/v1/connections", json=mine, headers=env.as_(env.lina))
    assert r.status_code == 422
    assert r.json()["details"]["report"]["failure"] == "unsafe_address"

    # 列表里有它，不带地址、账号
    (seen,) = (await env.http.get("/v1/connections", headers=env.as_(env.lina))).json()
    assert (seen["conn_uuid"], seen["name"], seen["source"]) == (conn_uuid, "平台数据", "provided")
    assert {seen[k] for k in ("host", "port", "database", "account")} == {None}

    # 能看表、建数据集、取数
    url = f"/v1/connections/{conn_uuid}"
    tables = (await env.http.get(f"{url}/tables", headers=env.as_(env.lina))).json()
    assert "dws_sales_m" in {t["name"] for t in tables}
    ds = await env.add_dataset(conn_uuid, visibility="public")
    query = {"query": {"dataset": ds["dataset_uuid"], "metrics": [env.metric(ds, "销售额")]}}
    r = await env.http.post("/v1/query", json=query, headers=env.as_(env.lina))
    assert r.json()["result"]["rows"][0][0] > 0, r.text

    # 改不了、删不掉，也不能借「测试」把密码发到别的地址去
    edit = {**BODY, "name": "改名", "version": 1}
    # 逐个：三种企业不能做的操作
    for method, path, body in (
        ("PUT", url, edit),
        ("DELETE", url, None),
        ("POST", f"{url}/test", {**edit, "host": "evil.test"}),
    ):
        r = await env.http.request(method, path, json=body, headers=env.as_(env.lina))
        assert (r.status_code, r.json()["code"]) == (403, "CONNECTION_PROVIDED"), path
    # 不带地址的测试可以
    r = await env.http.post(f"{url}/test", headers=env.as_(env.lina))
    assert r.json()["ok"] is True

    # 撤销：立刻取不到数（缓存里有也不给），数据集还在
    assert (await call(env, "DELETE")).status_code == 204
    r = await env.http.post("/v1/query", json=query, headers=env.as_(env.lina))
    assert r.json()["failure"]["code"] == "CONNECTION_REVOKED"
    r = await env.http.get(f"{url}/tables", headers=env.as_(env.lina))
    assert r.status_code == 503
    assert "已被平台停用" in r.json()["message"]
    (seen,) = (await env.http.get("/v1/connections", headers=env.as_(env.lina))).json()
    assert (seen["status"], seen["datasets"]) == ("revoked", 1)
    from atlas_report.db.session import get_sessionmaker

    async with get_sessionmaker()() as s:
        assert await s.scalar(text("SELECT password_kms FROM rp_connection")) is None

    # 再开通：编号不变，数据集接着能用
    r = await call(env, "PUT", BODY)
    assert r.json()["uuid"] == conn_uuid
    r = await env.http.post("/v1/query", json=query, headers=env.as_(env.lina))
    assert r.json()["result"]["rows"][0][0] > 0, r.text


async def test_register_again_overwrites(env: Env) -> None:
    first = (await call(env, "PUT", BODY)).json()["uuid"]
    r = await call(env, "PUT", {**BODY, "name": "平台数据（新）"})
    assert r.json()["uuid"] == first
    rows = (await env.http.get("/v1/connections", headers=env.as_(env.lina))).json()
    assert [r["name"] for r in rows] == ["平台数据（新）"]
    # 连不上的不存：原来那条照样能用
    r = await call(env, "PUT", {**BODY, "password": "wrong"})
    assert (r.status_code, r.json()["code"]) == (422, "CONNECTION_TEST_FAILED")
    r = await env.http.post(f"/v1/connections/{first}/test", headers=env.as_(env.lina))
    assert r.json()["ok"] is True
    # 企业可以有一个同名的
    assert (await env.add_dw(name="平台数据（新）"))["source"] == "own"


async def test_each_tenant_has_its_own(env: Env) -> None:
    mine = (await call(env, "PUT", BODY)).json()["uuid"]
    theirs = (await call(env, "PUT", BODY, tenant=OTHER_TENANT)).json()["uuid"]
    assert mine != theirs
    boss = env.uc.add("别家管理员", "boss", manager=True, tenant=OTHER_TENANT)
    rows = (await env.http.get("/v1/connections", headers=env.as_(boss))).json()
    assert [r["conn_uuid"] for r in rows] == [theirs]
    await call(env, "DELETE", tenant=OTHER_TENANT)
    rows = (await env.http.get("/v1/connections", headers=env.as_(env.lina))).json()
    assert [r["status"] for r in rows] == ["ok"]


async def test_only_that_key_and_that_provider(env: Env) -> None:
    # 运营中心的密钥、别的提供方名下、没签名：都不行
    assert (await call(env, "PUT", BODY, key=OPS_KEY)).status_code == 401
    assert (await call(env, "PUT", BODY, provider="someone")).status_code == 403
    path = f"/ops/v1/tenants/{TENANT}/provided-connections/dataplatform"
    assert (await env.http.delete(path)).status_code == 401
    # 反过来，这把密钥也删不了企业
    path = f"/ops/v1/tenants/{TENANT}"
    headers = sign(PROVIDER_KEY.encode(), "DELETE", path)
    assert (await env.http.delete(path, headers=headers)).status_code == 401
    # 没登记过，撤销也算成功
    assert (await call(env, "DELETE", tenant=uuid4())).status_code == 204


async def test_errors_do_not_reveal_the_address(env: Env) -> None:
    from atlas_report.connections import Connection, DbError, DbErrorKind
    from atlas_report.connections.runner import hide_address

    own = Connection(source="own")
    provided = Connection(source="provided")
    raw = DbError(DbErrorKind.UNREACHABLE, "连不上：Can't connect to MySQL server on '10.43.9.9'")
    assert hide_address(own, raw) is raw
    assert "10.43" not in hide_address(provided, raw).message
    lost = DbError(DbErrorKind.MISSING_COLUMN, "字段不存在：cost", column="cost")
    assert hide_address(provided, lost) is lost
