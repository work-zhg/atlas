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
    assert listed == {"items": [], "total": 0}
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
        for x in (await env.http.get("/v1/dashboards", headers=env.as_(env.wang))).json()["items"]
    }
    assert listed[d["dashboard_uuid"]]["starred"] is True
    # 看板详情里带用到的数据集定义
    assert sales["dataset_uuid"] in mine["datasets"]


async def test_list_pages_filters_and_summary(env: Env) -> None:
    async def make(name: str, group: str | None, who: Any, *, publish: bool) -> dict[str, Any]:
        d = (
            await env.http.post(
                "/v1/dashboards", json={"name": name, "group": group}, headers=env.as_(who)
            )
        ).json()
        if publish:
            r = await env.http.post(
                f"/v1/dashboards/{d['dashboard_uuid']}/publish",
                json={"published": True, "version": d["version"]},
                headers=env.as_(who),
            )
            assert r.status_code == 200, r.text
        return d

    a = await make("华东 100%", "销售", env.lina, publish=True)
    await make("华南", "销售", env.lina, publish=True)
    await make("产线", "生产", env.lina, publish=True)
    await make("李娜的草稿", "私下", env.lina, publish=False)
    await make("王磊的草稿", None, env.wang, publish=False)
    await env.http.put(
        f"/v1/dashboards/{a['dashboard_uuid']}/star", json={"on": True}, headers=env.as_(env.wang)
    )

    async def ls(who: Any = env.wang, **params: Any) -> tuple[list[str], int]:
        r = await env.http.get("/v1/dashboards", params=params, headers=env.as_(who))
        assert r.status_code == 200, r.text
        return [x["name"] for x in r.json()["items"]], r.json()["total"]

    # 按分组、名称排，没分组的在最后；别人的草稿不在里面，也不算进总数
    names, total = await ls()
    assert total == 4 and names[-1] == "王磊的草稿" and "李娜的草稿" not in names
    first, _ = await ls(size=3)
    second, total = await ls(size=3, page=2)
    assert first + second == names and total == 4
    assert await ls(view="starred") == (["华东 100%"], 1)
    assert await ls(view="mine") == (["王磊的草稿"], 1)
    assert await ls(view="draft") == (["王磊的草稿"], 1)
    assert (await ls(group="销售"))[1] == 2
    # % 按字面搜，不当通配符
    assert await ls(q="100%") == (["华东 100%"], 1)
    assert (await ls(q="%"))[1] == 1
    # 能改的：普通成员只有自己的，报表管理员是能看到的全部
    assert await ls(editable=True) == (["王磊的草稿"], 1)
    assert (await ls(env.zhang, editable=True))[1] == 3
    assert (await ls(sort="updated"))[0][0] == "王磊的草稿"

    s = (await env.http.get("/v1/dashboards/summary", headers=env.as_(env.wang))).json()
    assert s["counts"] == {"all": 4, "starred": 1, "mine": 1, "draft": 1}
    # 别人草稿的分组名不露出来
    assert {g["name"]: g["dashboards"] for g in s["groups"]} == {"生产": 1, "销售": 2}


async def test_list_counts_charts_without_loading_them(env: Env) -> None:
    sales, d = await _setup(env)
    r = await env.http.post(
        f"/v1/dashboards/{d['dashboard_uuid']}/charts",
        json={**_chart(sales), "version": d["version"]},
        headers=env.as_(env.lina),
    )
    assert r.status_code == 201, r.text
    listed = (await env.http.get("/v1/dashboards", headers=env.as_(env.lina))).json()["items"]
    assert [x["charts_count"] for x in listed] == [1]

    # 数据集的「使用情况」：分页；别人的草稿只说有一张图在用
    used = f"/v1/datasets/{sales['dataset_uuid']}/usage"
    mine = (await env.http.get(used, headers=env.as_(env.lina))).json()
    assert mine["total"] == 1 and mine["items"][0]["dashboard_name"] == "李娜的看板"
    other = (await env.http.get(used, headers=env.as_(env.wang))).json()
    assert other["items"][0]["dashboard_uuid"] is None
    assert other["items"][0]["dashboard_name"] == "别人的草稿"
    assert (await env.http.get(used, params={"page": 2}, headers=env.as_(env.lina))).json() == {
        "items": [],
        "total": 1,
    }
