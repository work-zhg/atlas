"""看板：草稿只有主人看得到、主人和报表管理员能改、版本冲突、复制一份、复制图、收藏、只能用能看的数据集。"""

from __future__ import annotations

from typing import Any

from conftest import Env


async def _setup(env: Env) -> tuple[dict[str, Any], dict[str, Any]]:
    conn = await env.add_dw()
    sales = await env.add_dataset(conn["conn_uuid"], name="销售月汇总", visibility="public")
    d = (
        await env.http.post(
            "/v1/dashboards",
            json={"name": "李娜的看板", "group": "销售"},
            headers=env.as_(env.lina),
        )
    ).json()
    return sales, d


def _chart(sales: dict[str, Any], title: str = "销售额") -> dict[str, Any]:
    return {
        "title": title,
        "query": {"dataset": sales["dataset_uuid"], "metrics": [Env.metric(sales, "销售额")]},
        "view": {"type": "Kpi"},
        "width": 4,
    }


async def test_draft_only_owner_then_published(env: Env) -> None:
    _, d = await _setup(env)
    url = f"/v1/dashboards/{d['dashboard_uuid']}"
    assert (await env.http.get(url, headers=env.as_(env.wang))).status_code == 404
    # 报表管理员也看不到别人的草稿
    assert (await env.http.get(url, headers=env.as_(env.zhang))).status_code == 404
    listed = (await env.http.get("/v1/dashboards", headers=env.as_(env.wang))).json()
    assert listed == []
    r = await env.http.post(
        f"{url}/publish",
        json={"published": True, "version": d["version"]},
        headers=env.as_(env.lina),
    )
    assert r.status_code == 200
    seen = (await env.http.get(url, headers=env.as_(env.wang))).json()
    assert seen["editable"] is False and seen["owner_name"] == "李娜"
    assert (await env.http.get(url, headers=env.as_(env.zhang))).json()["editable"] is True


async def test_edit_rights_and_version(env: Env) -> None:
    sales, d = await _setup(env)
    url = f"/v1/dashboards/{d['dashboard_uuid']}"
    r = await env.http.post(
        f"{url}/publish",
        json={"published": True, "version": d["version"]},
        headers=env.as_(env.lina),
    )
    d = r.json()
    doc = {"name": "改名", "charts": [_chart(sales)], "version": d["version"]}
    r = await env.http.put(url, json=doc, headers=env.as_(env.wang))
    assert r.status_code == 403
    r = await env.http.put(url, json=doc, headers=env.as_(env.zhang))
    assert r.status_code == 200, r.text
    assert r.json()["name"] == "改名"
    # 拿旧版本再存：冲突
    r = await env.http.put(url, json=doc, headers=env.as_(env.lina))
    assert r.status_code == 409


async def test_chart_needs_readable_dataset(env: Env) -> None:
    conn = await env.add_dw()
    hr = await env.add_dataset(conn["conn_uuid"], table="dws_hr_cost_m", name="人力成本")
    d = (
        await env.http.post(
            "/v1/dashboards", json={"name": "王磊的看板"}, headers=env.as_(env.wang)
        )
    ).json()
    r = await env.http.post(
        f"/v1/dashboards/{d['dashboard_uuid']}/charts",
        json={
            "title": "人力成本",
            "query": {"dataset": hr["dataset_uuid"], "metrics": [Env.metric(hr, "人力成本")]},
            "view": {"type": "Kpi"},
            "version": d["version"],
        },
        headers=env.as_(env.wang),
    )
    assert r.status_code == 403
    assert r.json()["code"] == "NO_DATA_PERMISSION"


async def test_copy_and_copy_chart_and_star(env: Env) -> None:
    sales, d = await _setup(env)
    url = f"/v1/dashboards/{d['dashboard_uuid']}"
    r = await env.http.put(
        url,
        json={
            "name": d["name"],
            "charts": [_chart(sales)],
            "filters": [{"kind": "dimension", "title": "大区", "field_code": "region"}],
            "version": d["version"],
        },
        headers=env.as_(env.lina),
    )
    d = r.json()
    chart = d["charts"][0]["chart_uuid"]
    r = await env.http.put(
        url,
        json={
            "name": d["name"],
            "charts": [{**_chart(sales), "chart_uuid": chart}],
            "filters": [{**d["filters"][0], "links": {chart: None}}],
            "version": d["version"],
        },
        headers=env.as_(env.lina),
    )
    d = r.json()
    r = await env.http.post(
        f"{url}/publish",
        json={"published": True, "version": d["version"]},
        headers=env.as_(env.lina),
    )
    d = r.json()
    # 王磊复制一份到自己名下：草稿，图和筛选器（含逐张改的关联）都拷过去
    r = await env.http.post(f"{url}/copy", json={}, headers=env.as_(env.wang))
    mine = r.json()
    assert (
        mine["status"] == "draft" and mine["mine"] is True and mine["name"] == "李娜的看板（副本）"
    )
    new_chart = mine["charts"][0]["chart_uuid"]
    assert new_chart != chart
    assert mine["filters"][0]["links"] == {new_chart: None}
    # 再把李娜看板上的图复制到自己的看板
    r = await env.http.post(
        f"{url}/charts/{chart}/copy-to",
        json={"target": mine["dashboard_uuid"], "version": mine["version"]},
        headers=env.as_(env.wang),
    )
    assert r.status_code == 201, r.text
    mine = (
        await env.http.get(f"/v1/dashboards/{mine['dashboard_uuid']}", headers=env.as_(env.wang))
    ).json()
    assert len(mine["charts"]) == 2
    # 收藏
    r = await env.http.put(f"{url}/star", json={"on": True}, headers=env.as_(env.wang))
    listed = {
        x["dashboard_uuid"]: x
        for x in (await env.http.get("/v1/dashboards", headers=env.as_(env.wang))).json()
    }
    assert listed[d["dashboard_uuid"]]["starred"] is True
    # 看板详情里带用到的数据集定义
    assert sales["dataset_uuid"] in mine["datasets"]
