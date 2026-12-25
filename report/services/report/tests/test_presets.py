"""系统预置的看板：能重复装、内容没变就不动；谁都不能改，能复制。"""

from __future__ import annotations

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
    # 普通成员就能看：数据集是公开的
    assert all(d["readable"] for d in again["datasets"].values())
    (conn,) = (await env.http.get("/v1/connections", headers=env.as_(env.lina))).json()
    assert (conn["source"], conn["host"]) == ("provided", None)


async def test_upgrade_keeps_ids(env: Env) -> None:
    """改了预置再装：看板、没改的图还是原来的编号，收藏和链接不断。"""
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
    # 逐个：改、发布、删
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
    # 逐个：看板上每张图各取一次数，和浏览器一样
    for c in d["charts"]:
        body = {"dashboard": d["dashboard_uuid"], "chart": c["chart_uuid"], "filters": {}}
        out = (await env.http.post("/v1/query", json=body, headers=env.as_(env.wang))).json()
        assert out["ok"], (c["title"], out)
        assert out["result"]["rows"], c["title"]


@pytest.mark.parametrize("span", MINUTE_PRESETS)
async def test_top_five_really_draws_five(env: Env, prom: FakePrometheus, span: str) -> None:
    """标题写着「最高的 5 个」，看多久都得是 5 条：看得久格子多，曾经被默认的 1000 行截成 3 条。"""
    prom.lines = [({"service": f"s{i}"}, lambda _, v=i: v / 10) for i in range(8)]
    await install(env)
    d = await board(env)
    (when,) = [f["filter_uuid"] for f in d["filters"] if f["kind"] == "time"]
    # 逐个：有「最高几个」的图各取一次数
    for c in [c for c in d["charts"] if c["query"]["top"] and len(c["query"]["dims"]) == 2]:
        body = {"dashboard": d["dashboard_uuid"], "chart": c["chart_uuid"], "filters": {when: span}}
        out = (await env.http.post("/v1/query", json=body, headers=env.as_(env.wang))).json()
        names = {r[1] for r in out["result"]["rows"]}
        assert names == {"s3", "s4", "s5", "s6", "s7"}, (c["title"], names)
        assert out["result"]["truncated"] is False


def test_lines_match_base_alerts() -> None:
    """看板上的告警线和真正会响的告警是同一个数。"""
    rules = {
        r["alert"]: r["expr"]
        for g in yaml.safe_load(BASE_RULES.read_text())["groups"]
        for r in g["rules"]
    }
    assert rules["内存快满"].strip().endswith(f"> {MEMORY_LINE}")
    assert rules["磁盘偏满"].strip().endswith(f">= {DISK_LINE}")
