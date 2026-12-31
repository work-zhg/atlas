from __future__ import annotations

from typing import Any

import mock_pg
from conftest import DW_DB, LOCAL_KMS, RO_PASSWORD, Env
from fake_dw import FakeWarehouse

JSON = {"Content-Type": "application/json"}


async def test_add_tests_first_and_keeps_only_ciphertext(env: Env) -> None:
    conn = await env.add_dw()
    assert conn["server_version"].startswith("PostgreSQL ")
    assert conn["writable"] is False
    assert conn["status"] == "ok"
    assert "password" not in conn and "password_kms" not in conn
    stored = mock_pg.rows("rp_connection")[0]["password_kms"]
    assert stored.startswith("kms:v1:report.connection-password:")
    assert RO_PASSWORD not in stored
    assert ("encrypt", "report.connection-password") in LOCAL_KMS.calls


async def test_test_reports_tables_and_writable_account(env: Env) -> None:
    body = {
        "name": "超级账号",
        "kind": "postgresql",
        "host": "dw.test",
        "port": 5432,
        "database": DW_DB,
        "schema": "publish",
        "account": "atlas",
        "password": "atlas",
    }
    r = await env.http.post("/v1/connections/test", json=body, headers=env.as_(env.lina))
    report = r.json()
    assert report["ok"] is True
    assert report["tables"] == 4
    assert report["writable"] is True
    assert "建议使用只读账号" in report["message"]


async def test_platform_network_is_refused(env: Env) -> None:
    body = {
        "name": "内网",
        "kind": "postgresql",
        "host": "svc.test",
        "database": "x",
        "account": "a",
        "password": "b",
    }
    r = await env.http.post("/v1/connections/test", json=body, headers=env.as_(env.lina))
    assert r.json()["failure"] == "unsafe_address"
    assert "平台内部网络" in r.json()["message"]
    r = await env.http.post("/v1/connections", json=body, headers=env.as_(env.lina))
    assert r.status_code == 422
    assert r.json()["code"] == "CONNECTION_TEST_FAILED"
    r = await env.http.post(
        "/v1/connections/test", json={**body, "host": "10.43.1.2"}, headers=env.as_(env.lina)
    )
    assert r.json()["failure"] == "unsafe_address"


async def test_wrong_password_fails(env: Env) -> None:
    body = {
        "name": "错密码",
        "kind": "postgresql",
        "host": "dw.test",
        "port": 5432,
        "database": DW_DB,
        "account": "report_ro",
        "password": "nope",
    }
    r = await env.http.post("/v1/connections/test", json=body, headers=env.as_(env.lina))
    assert r.json()["failure"] == "auth_failed"


async def test_tables_and_columns_with_comments(env: Env) -> None:
    conn = await env.add_dw()
    r = await env.http.get(f"/v1/connections/{conn['conn_uuid']}/tables", headers=env.as_(env.lina))
    tables = {t["name"]: t for t in r.json()}
    assert tables["dws_sales_m"]["comment"] == "销售月汇总（大区 × 渠道）"
    r = await env.http.get(
        f"/v1/connections/{conn['conn_uuid']}/tables/dws_sales_m", headers=env.as_(env.lina)
    )
    cols = {c["name"]: c for c in r.json()["columns"]}
    assert cols["amount"]["label"] == "销售额"
    assert cols["amount"]["kind"] == "number"
    assert cols["stat_month"]["kind"] == "time"
    assert cols["region"]["kind"] == "dimension"


async def test_update_needs_retest_and_version(env: Env) -> None:
    conn = await env.add_dw()
    url = f"/v1/connections/{conn['conn_uuid']}"
    base = {
        "name": "经营数据源（只读副本）",
        "kind": "postgresql",
        "host": "dw.test",
        "port": 5432,
        "database": DW_DB,
        "schema": "publish",
        "account": "report_ro",
        "timeout_s": 10,
    }
    r = await env.http.put(
        url, json={**base, "version": conn["version"]}, headers=env.as_(env.lina)
    )
    assert r.status_code == 200, r.text
    assert r.json()["report"] is None
    assert r.json()["connection"]["timeout_s"] == 10
    r = await env.http.put(
        url, json={**base, "version": conn["version"]}, headers=env.as_(env.lina)
    )
    assert r.status_code == 409
    latest = (await env.http.get(url, headers=env.as_(env.lina))).json()
    r = await env.http.put(
        url,
        json={**base, "account": "nobody", "version": latest["version"]},
        headers=env.as_(env.lina),
    )
    assert r.status_code == 422


async def test_limits_cannot_exceed_system_params(env: Env) -> None:
    conn = await env.add_dw(timeout_s=999, max_concurrent=99)
    assert conn["timeout_s"] == 30
    assert conn["max_concurrent"] == 8


async def test_only_manager(env: Env) -> None:
    r = await env.http.get("/v1/connections", headers=env.as_(env.wang))
    assert r.status_code == 403
    assert r.json()["code"] == "MANAGER_ONLY"


async def test_datasets_stay_when_their_source_is_deleted(env: Env) -> None:
    conn = await env.add_dw()
    ds = await env.add_dataset(conn["conn_uuid"])
    await env.call(env.lina, "DELETE", f"/connections/{conn['conn_uuid']}", status=204)
    left = await env.call(env.lina, "GET", f"/datasets/{ds['dataset_uuid']}")
    assert (left["name"], left["source_names"]) == (ds["name"], [])
    out = await env.call(env.lina, "GET", f"/datasets/{ds['dataset_uuid']}/rows")
    assert (out["ok"], out["failure"]["code"]) == (False, "CONNECTION_DELETED")


async def test_checking_a_source_is_not_changing_it(env: Env) -> None:
    conn = await env.add_dw()
    url = f"/connections/{conn['conn_uuid']}"
    await env.call(env.lina, "POST", f"{url}/test")
    seen = await env.call(env.lina, "GET", url)
    assert seen["checked_at"] > conn["checked_at"]
    assert seen["updated_at"] == conn["updated_at"]
    out = await env.call(env.lina, "PUT", url, _saved(conn, description="订单"))
    assert out["connection"]["updated_at"] > conn["updated_at"]


async def test_the_list_counts_the_datasets_of_each_source(env: Env) -> None:
    used, idle = await env.add_dw(), await env.add_dw(name="没人用的")
    await env.add_dataset(used["conn_uuid"])
    rows = await env.call(env.lina, "GET", "/connections")
    assert {c["name"]: c["datasets"] for c in rows} == {used["name"]: 1, idle["name"]: 0}


async def _status(env: Env, conn: dict[str, Any]) -> str:
    rows = (await env.http.get("/v1/connections", headers=env.as_(env.lina))).json()
    return next(c["status"] for c in rows if c["conn_uuid"] == conn["conn_uuid"])


def _saved(conn: dict[str, Any], **over: Any) -> dict[str, Any]:
    keys = ("name", "kind", "host", "port", "database", "schema", "account", "version")
    return {**{k: conn[k] for k in keys}, **over}


async def test_testing_a_saved_connection_without_content_records_the_result(
    env: Env, dw: FakeWarehouse
) -> None:
    conn = await env.add_dw()
    url = f"/v1/connections/{conn['conn_uuid']}/test"
    dw.down = True
    r = await env.http.post(url, content="null", headers=env.as_(env.lina) | JSON)
    assert r.status_code == 200, r.text
    assert (r.json()["ok"], await _status(env, conn)) == (False, "unreachable")
    dw.down = False
    r = await env.http.post(url, content="null", headers=env.as_(env.lina) | JSON)
    assert (r.json()["ok"], await _status(env, conn)) == (True, "ok")


async def test_testing_the_unchanged_form_counts_changed_content_does_not(
    env: Env, dw: FakeWarehouse
) -> None:
    conn = await env.add_dw()
    url = f"/v1/connections/{conn['conn_uuid']}/test"
    dw.down = True
    await env.http.post(url, json=_saved(conn), headers=env.as_(env.lina))
    assert await _status(env, conn) == "unreachable"
    dw.down = False
    other = _saved(conn, account="atlas", password="atlas")
    assert (await env.http.post(url, json=other, headers=env.as_(env.lina))).json()["ok"]
    assert await _status(env, conn) == "unreachable", "测的是没保存的内容，不算数"
    await env.http.post(url, json=_saved(conn), headers=env.as_(env.lina))
    assert await _status(env, conn) == "ok"
