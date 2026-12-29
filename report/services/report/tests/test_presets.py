from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
import yaml
from atlas_report.connections import DbError
from atlas_report.dashboards import MINUTE_PRESETS
from atlas_report.presets import BOARDS, HOST_CONTAINER, PresetBoard
from atlas_report.presets.host_container import DISK_LINE, MEMORY_LINE
from atlas_tenancy import TenantScope
from conftest import Env
from fake_prom import FakePrometheus
from fakes import TENANT

URL = "http://prom.test:9090"
BASE_RULES = Path(__file__).parents[4] / "deploy/local/observability/base-rules.yaml"


async def install(env: Env, boards: Sequence[PresetBoard] = BOARDS) -> list[str]:
    with TenantScope.enter(TENANT):
        async with env.rp.sessions() as session:
            changed = await env.rp.presets(session, TENANT).install(URL, boards)
            await session.commit()
    return changed


async def board(env: Env) -> dict[str, Any]:
    headers = env.as_(env.wang)
    (row,) = (await env.http.get("/v1/dashboards", headers=headers)).json()["items"]
    r = await env.http.get(f"/v1/dashboards/{row['dashboard_uuid']}", headers=headers)
    return r.json()


async def test_install_twice_changes_nothing(env: Env) -> None:
    assert await install(env) == ["容器资源", "容器重启", "主机资源", "主机与容器"]
    first = await board(env)
    assert await install(env) == []
    again = await board(env)
    assert (again["version"], again["updated_at"]) == (first["version"], first["updated_at"])
    assert all(d["readable"] for d in again["datasets"].values())
    (conn,) = (await env.http.get("/v1/connections", headers=env.as_(env.lina))).json()
    assert (conn["source"], conn["host"]) == ("provided", None)


async def test_upgrade_keeps_ids(env: Env) -> None:
    await install(env)
    before = await board(env)
    fewer = replace(
        HOST_CONTAINER,
        charts=tuple(
            replace(c, title="内存") if c.code == "memory_top" else c
            for c in HOST_CONTAINER.charts[1:]
        ),
    )
    assert await install(env, [fewer]) == ["主机与容器"]
    after = await board(env)
    assert after["dashboard_uuid"] == before["dashboard_uuid"]
    assert after["version"] == before["version"] + 1
    assert [c["chart_uuid"] for c in after["charts"]] == [
        c["chart_uuid"] for c in before["charts"][1:]
    ]
    assert "内存" in [c["title"] for c in after["charts"]]


async def test_name_taken_by_company(env: Env) -> None:
    conn = await env.add_dw()
    await env.add_dataset(conn["conn_uuid"], name="容器资源")
    await install(env)
    r = await env.http.get("/v1/datasets", headers=env.as_(env.lina))
    assert {d["name"] for d in r.json()["items"]} >= {"容器资源", "容器资源（系统预置）"}


async def test_presets_read_in_the_language_of_the_person(env: Env) -> None:
    await install(env)
    headers = {**env.as_(env.wang), "Accept-Language": "en-US"}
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
        await env.http.get(f"/v1/dashboards/{copied['dashboard_uuid']}", headers=env.as_(env.wang))
    ).json()
    assert kept["name"] == "Hosts and containers (copy)"
    assert kept["group"] == "Platform monitoring"


async def test_cached_results_do_not_keep_the_language(env: Env) -> None:
    await install(env)
    shown = await board(env)
    top = next(c for c in shown["charts"] if c["title"] == "内存使用率最高的 5 个服务")
    body = {"query": top["query"]}

    async def labels(locale: str) -> list[str]:
        headers = {**env.as_(env.wang), "Accept-Language": locale}
        r = await env.http.post("/v1/query", json=body, headers=headers)
        return [c["label"] for c in r.json()["result"]["columns"]]

    assert await labels("en-US") == ["Time", "Service", "Memory usage"]
    assert await labels("zh-CN") == ["时间", "服务", "内存使用率"]


async def test_unreachable_installs_nothing(env: Env, prom: FakePrometheus) -> None:
    prom.down = True
    with pytest.raises(Exception) as e:
        await install(env)
    assert not isinstance(e.value, DbError)
    r = await env.http.get("/v1/dashboards", headers=env.as_(env.lina))
    assert r.json()["total"] == 0


async def test_readonly_but_copyable(env: Env) -> None:
    await install(env)
    d, headers = await board(env), env.as_(env.lina)
    url = f"/v1/dashboards/{d['dashboard_uuid']}"
    assert (d["preset"], d["editable"]) == (True, False)
    r = await env.http.get("/v1/dashboards?editable=true", headers=headers)
    assert r.json()["total"] == 0
    for method, path, body in (
        ("PUT", url, {"name": "改名", "version": d["version"]}),
        ("POST", f"{url}/publish", {"published": False, "version": d["version"]}),
        ("DELETE", url, None),
        (
            "DELETE",
            f"/v1/datasets/{next(iter(d['datasets']))}/fields/pod?version=1",
            None,
        ),
    ):
        r = await env.http.request(method, path, json=body, headers=headers)
        assert (r.status_code, r.json()["code"]) == (403, "PRESET_READONLY"), r.text

    copied = (await env.http.post(f"{url}/copy", json={}, headers=headers)).json()
    assert (copied["preset"], copied["editable"], copied["mine"]) == (False, True, True)
    assert len(copied["charts"]) == len(d["charts"])


async def test_every_chart_gets_data(env: Env, prom: FakePrometheus) -> None:
    labels = {"service": "agent", "pod": "p", "container": "c", "node": "n", "reason": "Error"}
    prom.lines = [({**labels, "__metric__": str(i)}, lambda _: 0.5) for i in range(5)]
    await install(env)
    d = await board(env)
    for c in d["charts"]:
        body = {"dashboard": d["dashboard_uuid"], "chart": c["chart_uuid"], "filters": {}}
        out = (await env.http.post("/v1/query", json=body, headers=env.as_(env.wang))).json()
        assert out["ok"], (c["title"], out)
        assert out["result"]["rows"], c["title"]


@pytest.mark.parametrize("span", MINUTE_PRESETS)
async def test_top_five_really_draws_five(env: Env, prom: FakePrometheus, span: str) -> None:
    prom.lines = [({"service": f"s{i}"}, lambda _, v=i: v / 10) for i in range(8)]
    await install(env)
    d = await board(env)
    (when,) = [f["filter_uuid"] for f in d["filters"] if f["kind"] == "time"]
    for c in [c for c in d["charts"] if c["query"]["top"] and len(c["query"]["dims"]) == 2]:
        body = {"dashboard": d["dashboard_uuid"], "chart": c["chart_uuid"], "filters": {when: span}}
        out = (await env.http.post("/v1/query", json=body, headers=env.as_(env.wang))).json()
        names = {r[1] for r in out["result"]["rows"]}
        assert names == {"s3", "s4", "s5", "s6", "s7"}, (c["title"], names)
        assert out["result"]["truncated"] is False


def test_lines_match_base_alerts() -> None:
    rules = {
        r["alert"]: r["expr"]
        for g in yaml.safe_load(BASE_RULES.read_text())["groups"]
        for r in g["rules"]
    }
    assert rules["内存快满"].strip().endswith(f"> {MEMORY_LINE}")
    assert rules["磁盘偏满"].strip().endswith(f">= {DISK_LINE}")
