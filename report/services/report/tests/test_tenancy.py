"""多企业：每一层都只看得到本企业；请求头的企业要和用户中心核对；运营接口删企业只删这个企业的。"""

from __future__ import annotations

import json
from typing import Any
from uuid import uuid4

from atlas_opsapi import OperatorStamp, sign
from conftest import OPS_KEY, REDIS_SERVICE, Env
from fakes import OTHER_TENANT, TENANT
from sqlalchemy import text


def ops_request(method: str, path: str, body: object = None) -> dict[str, Any]:
    raw = b"" if body is None else json.dumps(body).encode()
    stamp = OperatorStamp(operator_name="值班", idempotency_key=uuid4())
    headers = sign(OPS_KEY.encode(), method, path, raw, stamp=stamp)
    if body is not None:
        headers["Content-Type"] = "application/json"
    return {"content": raw, "headers": headers}


async def test_tenant_header_checked_against_user_center(env: Env) -> None:
    r = await env.http.get(
        "/v1/me", headers={"X-Uid": env.lina.uid, "X-Tenant-Id": str(OTHER_TENANT)}
    )
    assert r.status_code == 401
    assert r.json()["code"] == "TENANT_MISMATCH"
    r = await env.http.get("/v1/me", headers={"X-Tenant-Id": str(TENANT)})
    assert r.status_code == 401
    env.wang.can_access = False
    env.rp.access.forget(env.wang.uid, TENANT)
    r = await env.http.get("/v1/me", headers=env.as_(env.wang))
    assert r.status_code == 403


async def test_everything_stays_in_its_tenant(env: Env) -> None:
    conn = await env.add_dw()
    ds = await env.add_dataset(conn["conn_uuid"], visibility="public")
    d = (
        await env.http.post("/v1/dashboards", json={"name": "看板"}, headers=env.as_(env.lina))
    ).json()
    await env.http.post(
        f"/v1/dashboards/{d['dashboard_uuid']}/publish",
        json={"published": True, "version": d["version"]},
        headers=env.as_(env.lina),
    )
    boss = env.uc.add("别家管理员", "boss", manager=True, tenant=OTHER_TENANT)
    assert (await env.http.get("/v1/connections", headers=env.as_(boss))).json() == []
    assert (await env.http.get("/v1/datasets", headers=env.as_(boss))).json()["total"] == 0
    assert (await env.http.get("/v1/dashboards", headers=env.as_(boss))).json()["total"] == 0
    r = await env.http.get(f"/v1/datasets/{ds['dataset_uuid']}", headers=env.as_(boss))
    assert r.status_code == 404
    # 建不到别人的分析库上
    r = await env.http.post(
        "/v1/datasets",
        json={"conn_uuid": conn["conn_uuid"], "table": "dws_sales_m"},
        headers=env.as_(boss),
    )
    assert r.status_code == 404
    # 取不到别人数据集的数（公开的也只在本企业内）
    r = await env.http.post(
        "/v1/query",
        json={"query": {"dataset": ds["dataset_uuid"], "metrics": [env.metric(ds, "销售额")]}},
        headers=env.as_(boss),
    )
    assert r.json()["failure"]["code"] == "DATASET_DELETED"
    # 名字企业内唯一：别的企业可以同名
    other = await env.add_dw(person=boss)
    assert other["name"] == conn["name"]


async def test_ops_delete_purges_only_this_tenant(env: Env) -> None:
    conn = await env.add_dw()
    ds = await env.add_dataset(conn["conn_uuid"], visibility="public")
    await env.http.post(
        "/v1/query",
        json={"query": {"dataset": ds["dataset_uuid"], "metrics": [env.metric(ds, "销售额")]}},
        headers=env.as_(env.lina),
    )
    boss = env.uc.add("别家管理员", "boss", manager=True, tenant=OTHER_TENANT)
    await env.add_dw(person=boss)
    raw = env.rp.redis.raw
    mine = [k async for k in raw.scan_iter(match=f"atlas:{REDIS_SERVICE}:t:{TENANT}:*")]
    assert mine, "取过数，缓存里应该有本企业的键"

    path = f"/ops/v1/tenants/{TENANT}"
    while True:
        r = await env.http.request("DELETE", path, **ops_request("DELETE", path))
        assert r.status_code == 200, r.text
        if not r.json().get("remaining"):
            break
    assert [k async for k in raw.scan_iter(match=f"atlas:{REDIS_SERVICE}:t:{TENANT}:*")] == []
    from atlas_report.db.session import get_sessionmaker

    async with get_sessionmaker()() as s:
        rows = (await s.execute(text("SELECT tenant_uuid FROM rp_connection"))).scalars().all()
        assert rows == [OTHER_TENANT]
        assert await s.scalar(text("SELECT count(*) FROM rp_dataset")) == 0
    # 创建：什么都不用准备
    path = f"/ops/v1/tenants/{uuid4()}"
    r = await env.http.request("PUT", path, **ops_request("PUT", path, {}))
    assert r.status_code == 200, r.text
