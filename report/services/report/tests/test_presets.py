from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import replace
from typing import Any

import pytest
from atlas_jobs import JobContext, NoParams
from atlas_report.dashboards import MINUTE_PRESETS
from atlas_report.presets import BOARDS, HOST_CONTAINER, PresetBoard, PresetInstaller
from atlas_tenancy import TenantScope
from conftest import NOW, Env
from fakes import Person
from view_lake import PLATFORM


@pytest.fixture
def su(env: Env, chen: Person) -> Person:
    return env.uc.add("苏禾", "suhe", tenant=PLATFORM)


async def install(env: Env, boards: Sequence[PresetBoard] = BOARDS) -> list[str]:
    with TenantScope.enter(PLATFORM):
        async with env.rp.sessions() as session:
            changed = await PresetInstaller(session, PLATFORM).install(boards)
            await session.commit()
    return changed


async def run_job(env: Env, job: Any) -> None:
    await job.execute(JobContext(job.type, NOW), NoParams())


async def board(env: Env, who: Person) -> dict[str, Any]:
    (row,) = (await env.call(who, "GET", "/dashboards"))["items"]
    return await env.call(who, "GET", f"/dashboards/{row['dashboard_uuid']}")


async def test_install_twice_changes_nothing(env: Env, su: Person) -> None:
    assert await install(env) == ["容器资源", "容器重启", "主机资源", "主机与容器"]
    first = await board(env, su)
    assert await install(env) == []
    again = await board(env, su)
    assert (again["version"], again["updated_at"]) == (first["version"], first["updated_at"])
    assert all(d["readable"] for d in again["datasets"].values())


async def test_the_job_installs_once_the_platform_company_is_there(env: Env, su: Person) -> None:
    job = env.rp.preset_job()
    env.uc.has_platform = False
    await run_job(env, job)
    assert (await env.call(su, "GET", "/dashboards"))["total"] == 0
    env.uc.has_platform = True
    await run_job(env, env.rp.preset_job())
    assert (await board(env, su))["name"] == "主机与容器"
    assert (await env.call(env.lina, "GET", "/dashboards"))["total"] == 0


async def test_upgrade_keeps_ids(env: Env, su: Person) -> None:
    await install(env)
    before = await board(env, su)
    fewer = replace(
        HOST_CONTAINER,
        charts=tuple(
            replace(c, title="内存") if c.code == "memory_top" else c
            for c in HOST_CONTAINER.charts[1:]
        ),
    )
    assert await install(env, [fewer]) == ["主机与容器"]
    after = await board(env, su)
    assert after["dashboard_uuid"] == before["dashboard_uuid"]
    assert after["version"] == before["version"] + 1
    assert [c["chart_uuid"] for c in after["charts"]] == [
        c["chart_uuid"] for c in before["charts"][1:]
    ]
    assert "内存" in [c["title"] for c in after["charts"]]


async def test_name_taken_by_company(env: Env, chen: Person) -> None:
    conn = await env.add_dw(person=chen)
    await env.add_dataset(conn["conn_uuid"], person=chen, name="容器资源")
    await install(env)
    found = await env.call(chen, "GET", "/datasets")
    assert {d["name"] for d in found["items"]} >= {"容器资源", "容器资源（系统预置）"}


async def test_presets_read_in_the_language_of_the_person(env: Env, su: Person) -> None:
    await install(env)
    headers = {**env.as_(su), "Accept-Language": "en-US"}
    (row,) = (await env.http.get("/v1/dashboards", headers=headers)).json()["items"]
    assert (row["name"], row["group"], row["group_title"]) == (
        "Hosts and containers",
        "平台监控",
        "Platform monitoring",
    )
    found = await env.http.get("/v1/dashboards?q=containers", headers=headers)
    assert found.json()["total"] == 1

    url = f"/v1/dashboards/{row['dashboard_uuid']}"
    shown = (await env.http.get(url, headers=headers)).json()
    assert "Top 5 services by memory usage" in [c["title"] for c in shown["charts"]]
    assert [f["title"] for f in shown["filters"]] == ["Time", "Service"]
    assert "Alert threshold 90%" in str(shown["charts"])
    assert not re.search("[一-鿿]", str({**shown, "group": ""}))

    summary = (await env.http.get("/v1/dashboards/summary", headers=headers)).json()
    assert summary["groups"] == [
        {"name": "平台监控", "title": "Platform monitoring", "dashboards": 1}
    ]
    copied = (await env.http.post(f"{url}/copy", json={}, headers=headers)).json()
    kept = (
        await env.http.get(f"/v1/dashboards/{copied['dashboard_uuid']}", headers=env.as_(su))
    ).json()
    assert kept["name"] == "Hosts and containers (copy)"
    assert kept["group"] == "Platform monitoring"


async def test_cached_results_do_not_keep_the_language(env: Env, su: Person) -> None:
    await install(env)
    shown = await board(env, su)
    top = next(c for c in shown["charts"] if c["title"] == "内存使用率最高的 5 个服务")
    body = {"query": top["query"]}

    async def labels(locale: str) -> list[str]:
        headers = {**env.as_(su), "Accept-Language": locale}
        r = await env.http.post("/v1/query", json=body, headers=headers)
        return [c["label"] for c in r.json()["result"]["columns"]]

    assert await labels("en-US") == ["Time", "Service", "Memory usage"]
    assert await labels("zh-CN") == ["时间", "服务", "内存使用率"]


async def test_readonly_but_copyable(env: Env, su: Person, chen: Person) -> None:
    await install(env)
    d, headers = await board(env, su), env.as_(chen)
    url = f"/v1/dashboards/{d['dashboard_uuid']}"
    assert (d["preset"], d["editable"]) == (True, False)
    r = await env.http.get("/v1/dashboards?editable=true", headers=headers)
    assert r.json()["total"] == 0
    for method, path, body in (
        ("PUT", url, {"name": "改名", "version": d["version"]}),
        ("POST", f"{url}/publish", {"published": False, "version": d["version"]}),
        ("DELETE", url, None),
        ("DELETE", f"/v1/datasets/{next(iter(d['datasets']))}", None),
    ):
        r = await env.http.request(method, path, json=body, headers=headers)
        assert (r.status_code, r.json()["code"]) == (403, "PRESET_READONLY"), r.text

    (one, *_) = (await env.call(chen, "GET", "/datasets"))["items"]
    assert (one["preset"], one["locked"], one["owner_name"]) == (True, "内置数据集不能修改", "系统")
    copied = (await env.http.post(f"{url}/copy", json={}, headers=headers)).json()
    assert (copied["preset"], copied["editable"], copied["mine"]) == (False, True, True)
    assert len(copied["charts"]) == len(d["charts"])


async def test_every_chart_gets_data(env: Env, su: Person) -> None:
    labels = {"service": "agent", "pod": "p", "container": "c", "node": "n", "reason": "Error"}
    env.metrics.lines = [({**labels, "__metric__": str(i)}, lambda _: 0.5) for i in range(5)]
    await install(env)
    d = await board(env, su)
    for c in d["charts"]:
        body = {"dashboard": d["dashboard_uuid"], "chart": c["chart_uuid"], "filters": {}}
        out = (await env.http.post("/v1/query", json=body, headers=env.as_(su))).json()
        assert out["ok"], (c["title"], out)
        assert out["result"]["rows"], c["title"]


@pytest.mark.parametrize("span", MINUTE_PRESETS)
async def test_top_five_really_draws_five(env: Env, su: Person, span: str) -> None:
    env.metrics.lines = [({"service": f"s{i}"}, lambda _, v=i: v / 10) for i in range(8)]
    await install(env)
    d = await board(env, su)
    (when,) = [f["filter_uuid"] for f in d["filters"] if f["kind"] == "time"]
    for c in [c for c in d["charts"] if c["query"]["top"] and len(c["query"]["dims"]) == 2]:
        body = {"dashboard": d["dashboard_uuid"], "chart": c["chart_uuid"], "filters": {when: span}}
        out = (await env.http.post("/v1/query", json=body, headers=env.as_(su))).json()
        names = {r[1] for r in out["result"]["rows"]}
        assert names == {"s3", "s4", "s5", "s6", "s7"}, (c["title"], names)
        assert out["result"]["truncated"] is False
