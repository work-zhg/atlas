from __future__ import annotations

import json
from dataclasses import replace
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import httpx
import pytest
from atlas_base import utcnow
from atlas_dataplatform.catalog import CatalogProblem
from atlas_dataplatform.errors import Conflict, Unavailable
from atlas_dataplatform.views import (
    RegisterViews,
    SweepClosed,
    Tenant,
    UserCenterViews,
    ViewRegistration,
    definitions,
    problems,
)
from atlas_dataplatform.views.retired import RetiredOutlet
from atlas_dataviews import (
    Asker,
    ColumnType,
    Limits,
    LocalGate,
    Rows,
    ViewCatalog,
    ViewColumn,
    ViewKind,
    ViewQueries,
)
from atlas_tenancy import SystemReason, TenantScope
from sqlalchemy import select
from sqlglot import exp, parse_one
from world import D, World

A = UUID("0193aaaa-0000-7000-8000-000000000001")
B, PLATFORM = uuid4(), uuid4()
CALLS, USAGE, TOTALS = "dwd_model_call", "dws_model_usage_day", "dws_tenant_usage_day"
CLOSED = "00000000-0000-0000-0000-000000000000"


async def _registrations(world: World, tenant: UUID) -> dict[str, ViewRegistration]:
    async with world.dp.sessions() as s:
        with TenantScope.system(SystemReason.SWEEP):
            rows = await s.scalars(
                select(ViewRegistration).where(ViewRegistration.tenant_uuid == tenant)
            )
            return {r.view_name: r for r in rows}


async def test_views_are_published_with_their_catalog(world: World) -> None:
    assert await world.dp.views.publish() == ["tenant_views", "platform_views"]
    views = {v.name: v for v in world.warehouse.databases["tenant_views"]}
    assert list(views) == [CALLS, USAGE, "data_freshness", "view_catalog"], "目录最后换"
    assert views[USAGE].select.endswith("`cost` FROM `dw`.`dws_model_usage_day`")
    assert "tenant_uuid" in {c.name for c in views[USAGE].columns}
    platform = {v.name: v for v in world.warehouse.databases["platform_views"]}
    assert list(platform) == [TOTALS, "data_freshness", "view_catalog"]
    assert f"IN ('{TOTALS}')" in platform["data_freshness"].select
    assert TOTALS not in "".join(v.select for v in views.values()), "企业视图库里不提平台视图"
    assert {CALLS, USAGE, TOTALS, "data_freshness"} <= world.warehouse.ensured
    fresh = views["data_freshness"].select
    assert "COALESCE(`data_until`, CAST(DATE_ADD(`biz_date`, INTERVAL 1 DAY) AS DATETIME))" in fresh
    assert "COALESCE(`settled`, TRUE)" in fresh, "升级以前写的那几行，两列是空的"

    assert await world.dp.views.publish() == [], "没变就不动"
    world.warehouse.databases["tenant_views"].pop()
    assert await world.dp.views.publish() == ["tenant_views"], "被人动过就换回来"


class _Published:
    def __init__(self, world: World) -> None:
        self._databases = world.warehouse.databases

    async def rows(self, text: str, limits: Limits) -> Rows:
        if "information_schema" in text:
            return Rows(
                [],
                [(db, v.name, c.name) for db, vs in self._databases.items() for v in vs
                 for c in v.columns],
            )  # fmt: skip
        kinds = {k.database: k.value for k in ViewKind}
        if "view_catalog" in text:
            found = [(kinds[db], vs[-1]) for db, vs in self._databases.items()]
            return Rows([], [(kind, *row) for kind, v in found for row in _constants(v.select)])
        until = datetime(2026, 12, 23)
        return Rows([], [("tenant", n, until, "", True) for n in (CALLS, USAGE, TOTALS)])


def _constants(sql: str) -> list[tuple[str, str]]:
    tree = parse_one(sql, read="starrocks")
    return [(s.expressions[0].name, s.expressions[1].name) for s in tree.find_all(exp.Select)]


async def test_reports_and_alerts_can_read_what_was_published(world: World) -> None:
    await world.dp.views.publish()
    reader = _Published(world)
    queries = ViewQueries(
        reader, ViewCatalog(reader), LocalGate(total=lambda: 1, each=lambda: 1, wait_s=lambda: 1)
    )
    seen = {v.name: v for v in await queries.views(Asker(A, "u", platform=False))}
    assert set(seen) == {CALLS, USAGE}
    cost = seen[USAGE].column("cost")
    assert cost is not None
    assert (cost.type, cost.title["zh-CN"], cost.unit["en-US"]) == (
        ColumnType.NUMBER,
        "费用",
        "CNY",
    )
    assert seen[USAGE].title == {"zh-CN": "模型用量日汇总", "en-US": "Daily model usage"}
    assert {v.name for v in await queries.views(Asker(PLATFORM, "u", platform=True))} == {
        CALLS, USAGE, TOTALS,
    }  # fmt: skip


def test_what_cannot_be_published(world: World) -> None:
    views = {v.name: v for v in definitions(world.dp.catalog.topics.files)}
    assert problems([*views.values()]) == []
    totals, usage = views[TOTALS], views[USAGE]
    dept = ViewColumn("dept_name", ColumnType.TEXT, {"zh-CN": "部门", "en-US": "Department"})
    no_company = [c for c in usage.columns if c.name != "tenant_uuid"]
    half = ViewColumn("cost", ColumnType.NUMBER, {"zh-CN": "费用", "en-US": ""})
    quoted = {"zh-CN": "费用", "en-US": "Today's cost"}
    for view, why in (
        (replace(totals, columns=(*totals.columns, dept)), "不能包含人员"),
        (replace(usage, columns=tuple(no_company)), "缺少企业编号"),
        (replace(usage, columns=(*no_company, half)), "cost 的名称缺少"),
        (replace(usage, title=quoted), "直引号"),
    ):
        assert any(why in p for p in problems([view])), why
    world.dp.views.views = {TOTALS: replace(totals, columns=(*totals.columns, dept))}
    with pytest.raises(CatalogProblem, match="dept_name"):
        world.dp.views.check()


async def test_a_new_company_gets_the_company_views(world: World) -> None:
    world.grants.add(A)
    await world.dp.views.open(A)
    assert world.grants.registered[A, USAGE] == ("模型用量日汇总", "boss")
    assert world.grants.of(A) == {CALLS, USAGE}
    rows = await _registrations(world, A)
    assert {(r.state, r.failures) for r in rows.values()} == {("done", 0)}
    world.grants.registered.clear()
    await world.dp.views.open(A)
    await world.dp.views.register_missing(10)
    assert world.grants.registered == {}, "登记过的不再动，人家可能已经改了 Owner"


async def test_user_center_down_does_not_hold_up_a_new_company(world: World) -> None:
    world.grants.add(A)
    world.grants.fail = Unavailable("USERCENTER_REFUSED", "连不上")
    await world.dp.views.open(A)
    assert {r.state for r in (await _registrations(world, A)).values()} == {"waiting"}
    world.grants.fail = None
    await RegisterViews(world.dp.views).execute(None, None)  # type: ignore[arg-type]
    assert world.grants.of(A) == {CALLS, USAGE}


async def test_failures_are_tried_again_later(world: World) -> None:
    world.grants.add(A, admin=None)
    world.grants.add(B)
    assert await world.dp.views.register_missing(10) == 1, "一家不行，不影响别的"
    row = (await _registrations(world, A))[USAGE]
    assert (row.state, row.failures, row.error) == ("waiting", 1, "没有超级管理员")
    world.grants.companies[0] = Tenant(A, False, "boss")
    assert await world.dp.views.register_missing(10) == 0, "还没到再试的时间"
    world.clock.forward(minutes=5)
    assert await world.dp.views.register_missing(10) == 1
    row = (await _registrations(world, A))[USAGE]
    assert (row.state, row.failures, row.error) == ("done", 0, None)


async def test_platform_views_only_go_to_the_platform_company(world: World) -> None:
    world.grants.add(A)
    world.grants.add(PLATFORM, platform=True)
    await world.dp.views.register_missing(10)
    assert (world.grants.of(A), world.grants.of(PLATFORM)) == (
        {CALLS, USAGE},
        {CALLS, USAGE, TOTALS},
    )


async def test_a_new_view_reaches_every_company(world: World) -> None:
    views = world.dp.views
    new = views.views.pop(USAGE)
    for tenant in (A, B):
        world.grants.add(tenant)
    await views.register_missing(10)
    assert world.grants.of(B) == {CALLS}
    views.views[USAGE] = new
    await views.register_missing(10)
    assert (world.grants.of(A), world.grants.of(B)) == ({CALLS, USAGE}, {CALLS, USAGE})


async def test_closing_keeps_the_totals(world: World) -> None:
    views, wh = world.dp.views, world.warehouse
    with pytest.raises(Conflict):
        await views.purge(A, tables=5)
    mine = {"tenant_uuid": str(A), "tenant_name": "甲", "cost": 3}
    other = {"tenant_uuid": str(B), "tenant_name": "乙", "cost": 4}
    wh.live["ods_model_call", "p20261222"] = [dict(mine), dict(other)]
    wh.live[TOTALS, "p20261222"] = [dict(mine), dict(other)]
    await views.close(A)
    await views.close(A)
    assert await world.dp.closed.all() == [A]
    with pytest.raises(Conflict):
        await views.open(A)

    done: list[str] = []
    remaining, rounds = True, 0
    while remaining:
        codes, remaining = await views.purge(A, tables=3)
        done += codes
        rounds += 1
    assert done[0] == TOTALS, "先把合计并走，再删明细"
    assert (len(done), len(set(done)), rounds) == (14, 14, 5)
    assert wh.live["ods_model_call", "p20261222"] == [other], "只删它自己的"
    left = {(r["tenant_uuid"], r["tenant_name"]): r["cost"] for r in wh.live[TOTALS, "p20261222"]}
    assert left == {(str(B), "乙"): 4, (CLOSED, "已关闭的企业"): 3}
    assert await views.purge(A, tables=3) == ([], False)

    wh.live[TOTALS, "p20261223"] = [dict(mine)]
    job = SweepClosed(views, world.dp.retired, world.clock)
    world.clock.now = utcnow()
    await job.execute(None, None)  # type: ignore[arg-type]
    assert wh.live[TOTALS, "p20261223"] == [mine], "没到一天"
    world.clock.now = utcnow() + timedelta(days=1, minutes=1)
    await job.execute(None, None)  # type: ignore[arg-type]
    assert [r["tenant_uuid"] for r in wh.live[TOTALS, "p20261223"]] == [CLOSED]
    assert sum(r["cost"] for r in wh.live[TOTALS, "p20261222"]) == 7
    before = len(wh.purged)
    await job.execute(None, None)  # type: ignore[arg-type]
    assert len(wh.purged) == before


async def test_a_closed_company_is_not_registered_again(world: World) -> None:
    world.grants.add(A)
    await world.dp.views.close(A)
    await world.dp.views.register_missing(10)
    assert (world.grants.of(A), await _registrations(world, A)) == (set(), {})


async def test_old_databases_go_after_a_day(world: World) -> None:
    async with world.dp.sessions() as s, s.begin():
        with TenantScope.system(SystemReason.SWEEP):
            s.add_all(
                RetiredOutlet(
                    tenant_uuid=t, db_name=f"mart_{t.hex}", account=f"rpt_{t.hex}", status="open"
                )
                for t in (A, B)
            )
    for t in (A, B):
        await world.warehouse.create_database(f"mart_{t.hex}")
    world.clock.now = utcnow() + timedelta(hours=23)
    assert await world.dp.retired.drop_all(10) == 0, "还有人在读"
    await world.dp.retired.drop(B)
    assert [*world.warehouse.databases] == [f"mart_{A.hex}"], "关闭的企业马上删"
    world.clock.forward(hours=2)
    assert await world.dp.retired.drop_all(10) == 1
    assert world.warehouse.databases == {}
    assert {f"rpt_{A.hex}", f"alt_{A.hex}"} <= {*world.warehouse.dropped}
    assert await world.dp.retired.drop_all(10) == 0


async def test_registering_with_the_user_center() -> None:
    seen: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.path == "/open/v1/tenants":
            row = {"id": str(A), "code": "a", "name": "甲", "status": "active", "is_system": True}
            return httpx.Response(200, json=[row | {"admin_id": "u-1"}])
        return httpx.Response(201 if len(seen) < 3 else 500, json={})

    center = UserCenterViews("http://uc", httpx.MockTransport(handle))
    (tenant,) = await center.tenants()
    assert tenant == Tenant(A, True, "u-1")
    await center.register(tenant, {USAGE: "模型用量日汇总"})
    sent = seen[1]
    assert (sent.url.path, sent.headers["X-Caller-App"], sent.headers["X-Tenant-Id"]) == (
        "/open/v1/data-permissions/objects/batch",
        "dataplatform",
        str(A),
    )
    body: dict[str, Any] = json.loads(sent.content)
    (row,) = body["objects"]
    assert (body["data_code"], row["data_id"], row["data_name"]) == (
        "DataView",
        USAGE,
        "模型用量日汇总",
    )
    assert [(g["permission"], g["subject_id"]) for g in row["grants"]] == [("OWNER", "u-1")]
    with pytest.raises(Unavailable):
        await center.register(tenant, {USAGE: "模型用量日汇总"})
    with pytest.raises(Unavailable):
        await center.register(Tenant(A, False, None), {USAGE: ""})
    await center.aclose()


async def test_every_company_is_reconciled(world: World) -> None:
    from atlas_dataplatform.release import Filled

    usage, totals = await world.table(USAGE), await world.table(TOTALS)
    rules = [(r, usage) for r in world.dp.catalog.definition(TOTALS).totals]
    wh, sums = world.warehouse, [r.column for r, _ in rules]

    def row(tenant: object, cost: int) -> dict[str, Any]:
        numbers = dict.fromkeys(sums, 1) | {"cost": cost}
        return {
            "tenant_uuid": str(tenant),
            "tenant_name": "x",
            "biz_date": D,
            "model": "m",
        } | numbers

    wh.live[USAGE, "p20261222"] = [row(A, 3), row(B, 4)]
    for rows, ok in (
        ([row(A, 3), row(B, 4), row(CLOSED, 9)], True),
        ([row(A, 4), row(B, 3)], False),
        ([row(A, 3)], False),
    ):
        staging = world.dp.releases.staging(totals, D, uuid4().hex[:8])
        await world.dp.releases.stage(staging)
        wh.load(TOTALS, staging.name, rows)
        report, _ = await world.dp.releases.check(
            totals, staging, Filled(None, False), rules, run_uuid=uuid4(), attempt_no=1
        )
        assert report.blocked is not ok, report.describe()
