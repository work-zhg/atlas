"""分析库：添加前测试、地址检查、只读账号提醒、密码只存密文、在用的不能删、只有报表管理员能管。"""

from __future__ import annotations

from conftest import DW_DB, LOCAL_KMS, RO_PASSWORD, Env
from sqlalchemy import text


async def test_add_tests_first_and_keeps_only_ciphertext(env: Env) -> None:
    conn = await env.add_dw()
    assert conn["server_version"].startswith("PostgreSQL ")
    assert conn["writable"] is False
    assert conn["status"] == "ok"
    assert "password" not in conn and "password_kms" not in conn
    from atlas_report.db.session import get_sessionmaker

    async with get_sessionmaker()() as s:
        stored = await s.scalar(text("SELECT password_kms FROM rp_connection"))
    assert stored.startswith("kms:v1:report.connection-password:")
    assert RO_PASSWORD not in stored
    assert ("encrypt", "report.connection-password") in LOCAL_KMS.calls


async def test_test_reports_tables_and_writable_account(env: Env) -> None:
    body = {
        "name": "超级账号",
        "kind": "postgresql",
        "host": "dw.test",
        "port": 5433,
        "database": DW_DB,
        "schema": "publish",
        "account": "atlas",
        "password": "atlas",
    }
    r = await env.http.post("/v1/connections/test", json=body, headers=env.as_(env.lina))
    report = r.json()
    assert report["ok"] is True
    assert report["tables"] == 4
    # 能写只提醒，不拦
    assert report["writable"] is True
    assert "建议换只读账号" in report["message"]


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
    assert "平台自己的网络" in r.json()["message"]
    # 保存时服务端自己再测：同样被拒
    r = await env.http.post("/v1/connections", json=body, headers=env.as_(env.lina))
    assert r.status_code == 422
    assert r.json()["code"] == "CONNECTION_TEST_FAILED"
    # 直接写 IP 也一样
    r = await env.http.post(
        "/v1/connections/test", json={**body, "host": "10.43.1.2"}, headers=env.as_(env.lina)
    )
    assert r.json()["failure"] == "unsafe_address"


async def test_wrong_password_fails(env: Env) -> None:
    body = {
        "name": "错密码",
        "kind": "postgresql",
        "host": "dw.test",
        "port": 5433,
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
        "name": "经营分析库（只读副本）",
        "kind": "postgresql",
        "host": "dw.test",
        "port": 5433,
        "database": DW_DB,
        "schema": "publish",
        "account": "report_ro",
        "timeout_s": 10,
    }
    r = await env.http.put(
        url, json={**base, "version": conn["version"]}, headers=env.as_(env.lina)
    )
    assert r.status_code == 200, r.text
    # 只改了名字和超时：不用重测
    assert r.json()["report"] is None
    assert r.json()["connection"]["timeout_s"] == 10
    # 版本旧了
    r = await env.http.put(
        url, json={**base, "version": conn["version"]}, headers=env.as_(env.lina)
    )
    assert r.status_code == 409
    # 改了账号要重测：测不过就不保存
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


async def test_in_use_cannot_be_deleted(env: Env) -> None:
    conn = await env.add_dw()
    await env.add_dataset(conn["conn_uuid"])
    url = f"/v1/connections/{conn['conn_uuid']}"
    r = await env.http.delete(url, headers=env.as_(env.lina))
    assert r.status_code == 409
    assert r.json()["code"] == "CONNECTION_IN_USE"
