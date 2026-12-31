from __future__ import annotations

from atlas_monitoring.adoption.old import OldRule, OldSource
from atlas_tenancy import SystemReason, TenantScope
from conftest import ALERT_TOKEN
from kit import DISK, NODE_1, City, rule, when
from prometheus_client import REGISTRY
from sqlalchemy import select
from view_lake import NORTH, USAGE


async def test_alertmanager_only_rings_the_bell(city: City) -> None:
    chen = city.chen()
    group = await chen.channel()
    city.prometheus.answers[DISK] = [(NODE_1, 90)]
    d = rule(when("value >= 80", group), name="磁盘", query=DISK, columns=[])
    rule_uuid = await chen.save(d, engine="promql")
    await city.m.releases.watch()
    city.fires(rule_uuid, 0, **NODE_1)
    for token, status in ((None, 401), ("wrong", 401), (ALERT_TOKEN, 204)):
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        body = {"alerts": [{"labels": {"x": "别的"}}]}
        r = await city.http.post("/internal/alerts", json=body, headers=headers)
        assert r.status_code == status
    assert [a["name"] for a in await chen.firing()] == ["磁盘"]


async def test_closing_a_company_removes_everything(city: City) -> None:
    lin, han = city.lin(), city.lin("韩一")
    await lin.save(rule(when("cost > 50", await lin.channel())))
    await city.notify()
    with TenantScope.enter(NORTH):
        async with city.m.sessions() as s, s.begin():
            s.add(
                OldSource(
                    provider="dataplatform",
                    host="h",
                    port=1,
                    database="d",
                    account="a",
                    password_kms="x",
                )
            )
    await city.ops("DELETE", f"/ops/v1/tenants/{NORTH}")
    assert (await han("GET", "/rules"))["total"] == 0
    assert (await han("GET", "/alerts", ended=True))["total"] == 0
    assert (await han("GET", "/channels"))["total"] == 0
    with TenantScope.system(SystemReason.SWEEP):
        async with city.m.sessions() as s:
            assert [*await s.scalars(select(OldSource))] == []
            assert [*await s.scalars(select(OldRule))] == []


async def test_without_an_analysis_database(city: City) -> None:
    lin = city.lin()
    city.m.settings.views_host = ""
    assert (await lin("GET", "/me"))["views"] is False
    assert (await lin("GET", "/views"))["data"] == []
    await lin("GET", f"/views/{USAGE}", status=404)


async def test_metrics_are_searched(city: City) -> None:
    chen = city.chen()
    found = await chen("GET", "/metrics", q="memory")
    assert found == {
        "data": [{"name": "node_memory_MemTotal_bytes", "type": "gauge", "help": "Memory"}],
        "total": 1,
    }


async def test_unpriced_models_are_named(city: City) -> None:
    lin = city.lin()
    query = {"engine": "sql", "query": f"SELECT SUM(cost) AS cost FROM {USAGE}"}
    assert (await lin("POST", "/rules/run", query))["unpriced"] == []
    city.lake.unpriced(NORTH, "qwen4-35b")
    assert (await lin("POST", "/rules/run", query))["unpriced"] == ["qwen4-35b"]


async def test_what_runs_by_itself(city: City) -> None:
    city.m.register_jobs()
    city.m.jobs.start()
    running = {j.type for j in city.m.jobs.metrics()}
    await city.m.jobs.stop()
    assert running == {
        f"monitoring.{name}"
        for name in ("evaluate", "notify", "release", "alerts", "rules", "adopt", "cleanup")
    }
    city.m.export()
    try:
        names = {family.name for family in REGISTRY.collect()}
        assert {"business_alert_failing_companies", "notify_consecutive_failures"} <= names
    finally:
        city.m.withdraw()
