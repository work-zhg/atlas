from __future__ import annotations

import json
from datetime import timedelta
from typing import Any
from uuid import UUID, uuid4

import httpx
import pytest
from atlas_dataplatform.errors import Conflict, Unavailable
from atlas_dataplatform.outlet import (
    MonitoringSources,
    OutletSync,
    ReaderConnection,
    ReportConnections,
)
from atlas_dataplatform.outlet.model import Outlet, OutletStatus
from atlas_dataplatform.outlet.service import CONNECTION_NAME
from atlas_dataplatform.warehouse import ReaderRole
from atlas_opsapi.signature import verify
from atlas_tenancy import SystemReason, TenantScope
from conftest import ALERT_KEY, READER_KEY
from pydantic import SecretStr
from sqlalchemy import select, update
from world import D, World

A = UUID("0193aaaa-0000-7000-8000-000000000001")
DB, ACCOUNT = f"mart_{A.hex}", f"rpt_{A.hex}"
ALERTS = f"alt_{A.hex}"


async def _outlet(world: World, tenant: UUID = A) -> Outlet | None:
    async with world.dp.sessions() as s:
        with TenantScope.system(SystemReason.SWEEP):
            return await s.scalar(select(Outlet).where(Outlet.tenant_uuid == tenant))


async def test_open(world: World) -> None:
    await world.dp.outlets.open(A)
    views = {v.name: v for v in world.warehouse.databases[DB]}
    assert set(views) == {"dwd_model_call", "dws_model_usage_day", "data_freshness"}
    usage = views["dws_model_usage_day"]
    assert usage.select.endswith(f"WHERE `tenant_uuid` = '{A}'")
    assert "tenant_uuid" not in {c.name for c in usage.columns}
    assert {c.name: c.comment for c in usage.columns}["cost"] == "费用（元）"
    connection = world.registry.connections[A]
    assert (connection.database, connection.account) == (DB, ACCOUNT)
    password = connection.password
    assert world.warehouse.readers[ACCOUNT] == (password, DB)
    outlet = await _outlet(world)
    assert outlet is not None
    assert outlet.status == OutletStatus.OPEN
    assert outlet.connection_uuid == world.registry.ids[A]
    assert password not in repr(connection)

    await world.dp.outlets.open(A)
    again = world.registry.connections[A].password
    assert again != password
    assert world.warehouse.readers[ACCOUNT] == (again, DB)


async def test_half_open_is_finished_later(world: World) -> None:
    world.registry.fail = Unavailable("REPORT_UNREACHABLE", "连不上")
    with pytest.raises(Unavailable):
        await world.dp.outlets.open(A)
    outlet = await _outlet(world)
    assert outlet is not None
    assert outlet.status == OutletStatus.OPENING
    assert await world.dp.outlets.reconcile(10) == 0, "还是不行，不影响别的企业"
    world.registry.fail = None
    assert await world.dp.outlets.reconcile(10) == 1
    outlet = await _outlet(world)
    assert outlet is not None
    assert outlet.status == OutletStatus.OPEN
    assert await world.dp.outlets.reconcile(10) == 0


async def test_alerts_have_their_own_account(world: World) -> None:
    await world.dp.outlets.open(A)
    source, report = world.alerts.sources[A], world.registry.connections[A]
    assert (source.database, source.account) == (DB, ALERTS)
    assert source.password not in (report.password, "")
    assert world.warehouse.readers[ALERTS] == (source.password, DB)
    limits = world.warehouse.limits
    assert (limits[ACCOUNT].role, limits[ALERTS].role) == (ReaderRole.REPORT, ReaderRole.ALERT)
    assert limits[ALERTS].max_connections == 5


async def test_monitoring_down_does_not_hold_up_a_new_tenant(world: World) -> None:
    world.alerts.fail = Unavailable("MONITORING_UNREACHABLE", "连不上")
    assert await world.dp.outlets.open(A)
    outlet = await _outlet(world)
    assert outlet is not None
    assert (outlet.status, outlet.alert_registered_at) == (OutletStatus.OPEN, None)
    assert A in world.registry.connections
    job = OutletSync(world.dp.outlets, world.clock)
    await job.execute(None, None)  # type: ignore[arg-type]
    assert world.alerts.sources == {}
    world.alerts.fail = None
    report = world.registry.connections[A].password
    await job.execute(None, None)  # type: ignore[arg-type]
    assert world.alerts.sources[A].account == ALERTS
    assert world.registry.connections[A].password == report, "报表的账号不动"
    first = world.alerts.sources[A].password
    await job.execute(None, None)  # type: ignore[arg-type]
    assert world.alerts.sources[A].password == first, "登记好了就不再换"


async def test_no_monitoring_means_no_alert_account(world: World) -> None:
    world.alerts.installed = False
    await world.dp.outlets.open(A)
    await world.dp.outlets.publish_alerts()
    assert (world.alerts.sources, world.alerts.catalog) == ({}, {})
    assert [*world.warehouse.readers] == [ACCOUNT]
    assert await world.dp.outlets.reconcile(10) == 0
    world.alerts.installed = True
    assert await world.dp.outlets.reconcile(10) == 1, "后来装上了，给已有的企业补"
    assert A in world.alerts.sources
    world.alerts.fail = Unavailable("MONITORING_UNREACHABLE", "连不上")
    with pytest.raises(Unavailable):
        await world.dp.outlets.close(A)
    assert ALERTS in world.warehouse.readers


async def test_the_catalog_of_alerts_follows_the_published_tables(world: World) -> None:
    await world.dp.outlets.publish_alerts()
    catalog = world.alerts.catalog
    assert (catalog["timezone"], [c["key"] for c in catalog["categories"]]) == (
        "Asia/Shanghai",
        ["cost", "calls"],
    )
    (table,) = catalog["tables"]
    assert (table["table"], table["date"], table["deadline"]) == (
        "dws_model_usage_day",
        "biz_date",
        "07:00",
    )
    metrics = {m["key"]: m for m in table["metrics"]}
    assert metrics["model_cost"]["title"] == {"zh-CN": "模型费用", "en-US": "Model cost"}
    assert metrics["model_cost"]["gap"]["note"]["zh-CN"] == "未设置单价，费用按 0 计算"
    assert (metrics["model_failures"]["times"], metrics["model_failures"]["per"]) == (
        "100",
        ["call_count"],
    )
    await world.dp.outlets.open(A)
    view = next(v for v in world.warehouse.databases[DB] if v.name == table["table"])
    used = {c for m in table["metrics"] for k in ("add", "subtract", "per") for c in m.get(k, [])}
    used |= {d[k] for d in table["dimensions"] for k in ("id", "name")}
    assert used <= {c.name for c in view.columns}


async def test_new_columns_reach_every_tenant(world: World) -> None:
    other = uuid4()
    for t in (A, other):
        await world.dp.outlets.open(t)
    password = world.registry.connections[A].password
    async with world.dp.sessions() as s, s.begin():
        with TenantScope.system(SystemReason.SWEEP):
            await s.execute(update(Outlet).values(views_version="old"))
    world.warehouse.databases = {name: [] for name in world.warehouse.databases}
    assert await world.dp.outlets.reconcile(10) == 2
    assert all(len(v) == 3 for v in world.warehouse.databases.values())
    assert world.registry.connections[A].password == password, "只换视图，不动账号"


async def test_close_and_purge(world: World) -> None:
    dp, wh = world.dp, world.warehouse
    with pytest.raises(Conflict):
        await dp.outlets.purge(A, tables=5)
    await dp.outlets.open(A)
    table = await world.table("ods_model_call")
    wh.live["ods_model_call", "p20261222"] = [{"tenant_uuid": str(A)}, {"tenant_uuid": "other"}]
    await dp.outlets.close(A)
    await dp.outlets.close(A)
    assert (wh.databases, wh.readers) == ({}, {})
    assert (world.registry.connections, world.alerts.sources) == ({}, {})
    assert await dp.closed.all() == [A]
    with pytest.raises(Conflict):
        await dp.outlets.open(A)

    done: list[str] = []
    remaining, rounds = True, 0
    while remaining:
        codes, remaining = await dp.outlets.purge(A, tables=3)
        done += codes
        rounds += 1
    assert (len(done), len(set(done)), rounds) == (11, 11, 4)
    assert await dp.releases.rows_of(table, D) == 1, "只删它自己的"
    assert await dp.outlets.purge(A, tables=3) == ([], False)

    wh.live["ods_model_call", "p20261222"].append({"tenant_uuid": str(A)})
    job = OutletSync(dp.outlets, world.clock)
    from atlas_base import utcnow

    world.clock.now = utcnow()
    await job.execute(None, None)  # type: ignore[arg-type]
    assert await dp.releases.rows_of(table, D) == 2, "没到一天"
    world.clock.now = utcnow() + timedelta(days=1, minutes=1)
    await job.execute(None, None)  # type: ignore[arg-type]
    assert await dp.releases.rows_of(table, D) == 1
    before = len(wh.purged)
    await job.execute(None, None)  # type: ignore[arg-type]
    assert len(wh.purged) == before


async def test_report_connections_signs_and_hides_the_password() -> None:
    seen: list[httpx.Request] = []
    answer = {"status": 200}

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        verify(
            READER_KEY.encode(), request.method, request.url.path, request.content, request.headers
        )
        return httpx.Response(answer["status"], json={"uuid": str(A)})

    registry = ReportConnections(
        "http://report",
        provider="dataplatform",
        key=SecretStr(READER_KEY),
        transport=httpx.MockTransport(handle),
    )
    connection = ReaderConnection(CONNECTION_NAME, "sr", 9030, DB, ACCOUNT, "p@ss")
    assert await registry.register(A, connection) == A
    assert seen[0].url.path == f"/ops/v1/tenants/{A}/provided-connections/dataplatform"
    body: dict[str, Any] = json.loads(seen[0].content)
    assert (body["kind"], body["password"], body["port"]) == ("starrocks", "p@ss", 9030)
    assert (body["name"], body["translations"]) == (
        "平台数据",
        {"en-US": {"name": "Platform data"}},
    )
    await registry.revoke(A)
    assert seen[1].method == "DELETE"
    answer["status"] = 500
    with pytest.raises(Unavailable) as refused:
        await registry.register(A, connection)
    assert "p@ss" not in refused.value.message
    await registry.aclose()


async def test_monitoring_sources_sign_with_their_own_key() -> None:
    seen: list[tuple[str, str, Any]] = []

    def handle(request: httpx.Request) -> httpx.Response:
        verify(
            ALERT_KEY.encode(), request.method, request.url.path, request.content, request.headers
        )
        body = json.loads(request.content) if request.content else None
        seen.append((request.method, request.url.path, body))
        return httpx.Response(409 if "bad" in str(body) else 200, json={"uuid": str(A)})

    sources = MonitoringSources(
        "http://monitoring",
        provider="dataplatform",
        key=SecretStr(ALERT_KEY),
        transport=httpx.MockTransport(handle),
    )
    connection = ReaderConnection(CONNECTION_NAME, "sr", 9030, DB, ALERTS, "p@ss")
    await sources.publish({"tables": []})
    await sources.register(A, connection)
    await sources.revoke(A)
    path = f"/ops/v1/tenants/{A}/alert-sources/dataplatform"
    assert [(m, p) for m, p, _ in seen] == [
        ("PUT", "/ops/v1/alert-catalogs/dataplatform"),
        ("PUT", path),
        ("DELETE", path),
    ]
    assert seen[1][2] == {
        "host": "sr",
        "port": 9030,
        "database": DB,
        "account": ALERTS,
        "password": "p@ss",
    }
    with pytest.raises(Unavailable, match="409"):
        await sources.publish({"tables": ["bad"]})
    await sources.aclose()
    off = MonitoringSources("", provider="dataplatform", key=None)
    assert not off.installed
    await off.aclose()
