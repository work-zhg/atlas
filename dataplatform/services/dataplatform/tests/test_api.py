from __future__ import annotations

import json
from collections.abc import AsyncIterator
from datetime import timedelta
from typing import Any
from uuid import uuid4

import httpx
import pytest
from atlas_dataplatform.api.app import create_app
from atlas_dataplatform.runs import FailureKind, TaskRun
from atlas_dataplatform.views import ViewRegistration
from atlas_opsapi import OperatorStamp, sign
from atlas_tenancy import SystemReason, TenantScope
from conftest import OPS_KEY
from fakes import beijing
from sqlalchemy import select, update
from world import D, World

A = uuid4()


class Ops:
    def __init__(self, http: httpx.AsyncClient) -> None:
        self.http = http

    async def __call__(
        self, method: str, path: str, body: Any = None, *, status: int = 200, key: str = OPS_KEY
    ) -> Any:
        raw = json.dumps(body, default=str).encode() if body is not None else b""
        full = f"/ops/v1{path}"
        headers = sign(key.encode(), method, full, raw, stamp=OperatorStamp(operator_name="小李"))
        r = await self.http.request(
            method, full, content=raw, headers=headers | {"Content-Type": "application/json"}
        )
        assert r.status_code == status, r.text
        return r.json() if r.content else None


@pytest.fixture
async def ops(world: World) -> AsyncIterator[Ops]:
    app = create_app(settings=world.dp.settings, platform=world.dp)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as http:
        yield Ops(http)


async def test_signature_is_required(ops: Ops) -> None:
    assert (await ops.http.get("/ops/v1/pipeline/batches")).status_code == 401
    await ops("GET", "/pipeline/batches", key="wrong", status=401)
    assert (await ops.http.get("/healthz")).status_code == 200


async def test_tenant_create_and_delete(ops: Ops, world: World) -> None:
    await ops("PUT", f"/tenants/{A}", {"params": {}})
    async with world.dp.sessions() as s:
        with TenantScope.system(SystemReason.SWEEP):
            rows = [*await s.scalars(select(ViewRegistration))]
    assert {r.view_name for r in rows} == {"dwd_model_call", "dws_model_usage_day"}
    rounds = 0
    while (await ops("DELETE", f"/tenants/{A}"))["remaining"]:
        rounds += 1
        assert rounds < 20
    assert {t for _, t in world.warehouse.purged} == {A}
    assert (await ops("DELETE", f"/tenants/{A}"))["remaining"] is False
    await ops("PUT", f"/tenants/{A}", {"params": {}}, status=409)


async def test_overview_and_batches(ops: Ops, world: World) -> None:
    empty = await ops("GET", "/pipeline/overview")
    assert (empty["due"], empty["latest"]) == ("2026-12-22", None)
    (topic,) = empty["topics"]
    assert (topic["title"], topic["behind"], topic["late"]) == ("模型用量与费用", True, False)
    await world.dp.schedule.open_daily(world.clock())
    await world.dp.schedule.advance()
    (lease,) = await world.dp.queue.claim("w-1", 1)
    await world.dp.queue.fail(lease, FailureKind.CONFIG, "账号不对", copied=True)
    world.clock.forward(hours=6)
    overview = await ops("GET", "/pipeline/overview")
    assert overview["topics"][0]["late"] is True
    assert (overview["latest"]["total"], overview["latest"]["failed"]) == (14, 1)

    page = await ops("GET", "/pipeline/batches?limit=5")
    assert page["total"] == 1
    batch = await ops("GET", f"/pipeline/batches/{page['data'][0]['batch_uuid']}")
    runs = {r["task"]: r for r in batch["runs"]}
    layers = [r["layer"] for r in batch["runs"]]
    assert layers == sorted(layers, key=["ods", "dim", "dwd", "dws"].index), "按数据流过的先后排"
    failed = next(r for r in batch["runs"] if r["status"] == "failed")
    assert (failed["failure_kind"], failed["error"]) == ("config", "账号不对")
    assert set(runs["dim_user"]["waits_for"]) == {
        runs["ods_user"]["run_uuid"],
        runs["ods_dept"]["run_uuid"],
    }
    detail = await ops("GET", f"/pipeline/runs/{failed['run_uuid']}")
    assert [(a["worker"], a["outcome"]) for a in detail["attempts"]] == [("w-1", "failed")]
    await ops("POST", f"/pipeline/runs/{failed['run_uuid']}/rerun", {}, status=204)
    again = await ops("GET", f"/pipeline/runs/{failed['run_uuid']}")
    assert (again["status"], again["error"]) == ("waiting", None)
    missing = await ops("GET", f"/pipeline/batches/{uuid4()}", status=404)
    assert missing["code"] == "BATCH_NOT_FOUND"


async def test_overview_says_how_fresh_today_is(ops: Ops, world: World) -> None:
    (topic,) = (await ops("GET", "/pipeline/overview"))["topics"]
    assert (topic["live_until"], topic["live_behind"]) == (None, False)
    world.clock.now = beijing("2026-12-23 10:00")
    await world.dp.schedule.open_live(world.clock())
    await world.drive()
    world.clock.forward(minutes=11)
    (topic,) = (await ops("GET", "/pipeline/overview"))["topics"]
    assert (topic["live_until"], topic["live_behind"]) == ("2026-12-23T02:00:00+00:00", True)
    assert (topic["biz_date"], topic["behind"]) == (None, True), "当天的不算定稿"
    page = await ops("GET", "/pipeline/batches?kind=live")
    assert [b["kind"] for b in page["data"]] == ["live"]
    assert (await ops("GET", "/pipeline/batches"))["total"] == 0, "不说看哪种，就不列当天更新的"
    (run, *_) = (await ops("GET", f"/pipeline/batches/{page['data'][0]['batch_uuid']}"))["runs"]
    refused = await ops("POST", f"/pipeline/runs/{run['run_uuid']}/rerun", {}, status=409)
    assert refused["code"] == "RUN_LIVE"


async def test_retry_time_shows_only_while_waiting_for_it(ops: Ops, world: World) -> None:
    await world.dp.schedule.open_daily(world.clock())
    await world.dp.schedule.advance()
    (lease,) = await world.dp.queue.claim("w-1", 1)
    await world.dp.queue.fail(lease, FailureKind.TRANSIENT, "断了", copied=False)
    waiting = await ops("GET", f"/pipeline/runs/{lease.run_uuid}")
    assert (waiting["status"], waiting["failure_kind"]) == ("queued", "transient")
    assert waiting["retry_at"] is not None
    async with world.dp.sessions() as s, s.begin():
        await s.execute(update(TaskRun).values(not_before=None))
        await s.execute(
            update(TaskRun).where(TaskRun.run_uuid == lease.run_uuid).values(priority=1000)
        )
    (again,) = await world.dp.queue.claim("w-1", 1)
    assert again.run_uuid == lease.run_uuid
    running = await ops("GET", f"/pipeline/runs/{lease.run_uuid}")
    assert (running["status"], running["retry_at"]) == ("running", None)


async def test_tables_sources_alerts(ops: Ops, world: World) -> None:
    tables = await ops("GET", "/pipeline/tables")
    dws = next(t for t in tables["data"] if t["code"] == "dws_model_usage_day")
    assert (dws["view"], dws["every"]) == ("tenant", "minutes")
    assert {t["every"] for t in tables["data"]} == {"minutes"}, "要勤更新的表，上游也跟着更新"
    kinds = {t["code"]: t["view"] for t in tables["data"]}
    assert (kinds["dws_tenant_usage_day"], kinds["ods_tenant"]) == ("platform", None)
    assert (dws["upstreams"], dws["latest"]) == (["dwd_model_call"], None)
    ((source),) = (await ops("GET", "/pipeline/sources"))["data"]
    assert (source["code"], source["status"]) == ("modelgateway", "ok")
    text = json.dumps(source)
    assert world.business.spec.account not in text
    assert world.business.spec.host not in text
    assert (await ops("GET", "/pipeline/alerts")) == {"data": [], "total": 0}


async def test_backfill(ops: Ops, world: World) -> None:
    body = {
        "tasks": ["ods_user", "ods_dept"],
        "date_from": D - timedelta(days=2),
        "date_to": D,
        "with_downstream": False,
        "reason": " 补人员 ",
    }
    created = await ops("POST", "/pipeline/backfills", body, status=201)
    assert (created["operator"], created["reason"]) == ("运营：小李", "补人员")
    assert created["tasks"] == ["ods_dept", "ods_user"]
    listed = await ops("GET", "/pipeline/backfills")
    assert (listed["total"], listed["data"][0]["status"]) == (1, "running")
    await ops("POST", "/pipeline/backfills", body | {"reason": " "}, status=422)
    refused = await ops("POST", "/pipeline/backfills", body | {"tasks": ["dim_user"]}, status=422)
    assert refused["code"] == "UPSTREAM_MISSING"
    assert refused["details"]["tables"]
    assert not any(code in refused["message"] for code in refused["details"]["tables"])
    await ops("POST", f"/pipeline/backfills/{created['backfill_uuid']}/cancel", status=204)
    await ops("POST", f"/pipeline/backfills/{created['backfill_uuid']}/cancel", status=409)


async def test_service_and_worker_start_and_stop(world: World) -> None:
    from atlas_dataplatform.api.worker import create_worker_app
    from atlas_kube import KubeApi

    kube = KubeApi(token=lambda: "t", transport=world.kube.transport()).namespace("atlas-sync")
    app = create_worker_app(settings=world.dp.settings, platform=world.dp, kube=kube)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as http,
    ):
        assert (await http.get("/readyz")).status_code == 200
