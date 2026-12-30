from __future__ import annotations

import asyncio
from typing import Any
from uuid import UUID

import pytest
from atlas_tenancy import TenantScope
from conftest import Env
from fakes import TENANT, Person

SALES = "销售月汇总"
TREND = {
    "title": "各大区销售额",
    "type": "Line",
    "dataset": SALES,
    "metrics": ["销售额"],
    "dims": ["统计月份", "大区"],
}
TOTAL = {
    "title": "销售额合计",
    "type": "Kpi",
    "dataset": SALES,
    "metrics": ["销售额"],
    "compare": "yoy",
}
RANK = {
    "title": "渠道毛利",
    "type": "Bar",
    "dataset": SALES,
    "metrics": ["毛利"],
    "dims": ["渠道"],
}
MONTHS = {"title": "时间", "kind": "time"}
BOARD = {
    "name": "销售月报",
    "group": "经营",
    "charts": [TOTAL, TREND, RANK],
    "filters": [MONTHS, {"title": "大区", "kind": "dimension", "field": "大区"}],
}


class Chat:
    def __init__(self, env: Env, person: Person) -> None:
        self.env = env
        self.person = person

    async def ask(self, method: str, path: str, status: int = 200, **kw: Any) -> Any:
        r = await self.env.http.request(
            method, f"/v1/outlines{path}", headers=self.env.as_(self.person), **kw
        )
        assert r.status_code == status, r.text
        return r.json()

    async def find(self, q: str = "") -> Any:
        return await self.ask("GET", "/search", params={"q": q})

    async def dataset(self, name: str = SALES, **kw: str) -> Any:
        return await self.ask("GET", "/dataset", params={"dataset": name, **kw})

    async def trial(self, status: int = 200, **body: Any) -> Any:
        return await self.ask("POST", "/trial", status, json=body)

    async def read(self, name: str = "销售月报", *, status: int = 200, data: bool = False) -> Any:
        params = {"dashboard": name, "data": data}
        return await self.ask("GET", "/dashboard", status, params=params)

    async def create(self, status: int = 200, **over: Any) -> Any:
        return await self.ask("POST", "/dashboards", status, json={**BOARD, **over})

    async def update(self, rev: int, status: int = 200, **edit: Any) -> Any:
        body = {"dashboard": "销售月报", "rev": rev, **edit}
        return await self.ask("PATCH", "/dashboard", status, json=body)

    async def publish(self, rev: int, status: int = 200) -> Any:
        body = {"dashboard": "销售月报", "rev": rev}
        return await self.ask("POST", "/dashboard/publish", status, json=body)

    async def page(self, link: str) -> Any:
        r = await self.env.http.get(
            f"/v1/dashboards/{link.rsplit('/', 1)[-1]}", headers=self.env.as_(self.person)
        )
        assert r.status_code == 200, r.text
        return r.json()


@pytest.fixture
async def shop(env: Env) -> Env:
    env.rp.settings.web_base_url = "https://atlas.test/report-ui"
    conn = (await env.add_dw())["conn_uuid"]
    await env.add_dataset(conn, name=SALES, visibility="public")
    await env.add_dataset(
        conn, "dws_production_d", name="生产", visibility="public", time_grain="day"
    )
    await env.add_dataset(conn, "dws_hr_cost_m", name="人力", visibility="private")
    return env


@pytest.fixture
def wang(shop: Env) -> Chat:
    return Chat(shop, shop.wang)


@pytest.fixture
def lina(shop: Env) -> Chat:
    return Chat(shop, shop.lina)


def chart(board: Any, title: str) -> Any:
    return next(c for c in board["charts"] if c["title"] == title)


async def test_find_lists_what_the_user_can_use(wang: Chat, lina: Chat) -> None:
    found = await wang.find()
    assert {d["name"] for d in found["datasets"]} == {SALES, "生产"}
    assert found["can_manage_datasets"] is False
    assert found["datasets_link"] == "https://atlas.test/report-ui/datasets"
    assert {d["name"] for d in (await lina.find())["datasets"]} >= {SALES, "人力"}
    assert (await lina.find())["can_manage_datasets"] is True


async def test_every_word_has_to_match_somewhere(wang: Chat) -> None:
    await wang.create()
    assert [d["name"] for d in (await wang.find("毛利 渠道"))["datasets"]] == [SALES]
    assert (await wang.find("毛利 工厂"))["datasets"] == []
    assert [d["name"] for d in (await wang.find("渠道毛利"))["dashboards"]] == ["销售月报"]
    assert [d["name"] for d in (await wang.find("经营 月报"))["dashboards"]] == ["销售月报"]
    assert (await wang.find("100%_"))["dashboards"] == []


async def test_reading_a_dataset_says_what_it_can_draw(wang: Chat) -> None:
    out = await wang.dataset(field="大区")
    assert out["dims"] == ["大区", "渠道"]
    assert {"name": "销售额", "about": None, "formula": "SUM([销售额])", "type": "decimal"} in out[
        "metrics"
    ]
    assert out["time"]["grains"] == ["month", "quarter", "year"]
    assert out["time"]["latest"] == "2026-11"
    assert out["values"] == ["华东", "华南"]
    assert (await wang.dataset(field="大区", q="东"))["values"] == ["华东"]
    daily = await wang.dataset("生产")
    assert daily["time"]["latest"] == "2026-12-09"
    assert "l14" in [x["range"] for x in daily["time"]["ranges"]]


async def test_unknown_names_come_back_with_the_choices(wang: Chat) -> None:
    r = await wang.ask("GET", "/dataset", 422, params={"dataset": "采购"})
    assert r["code"] == "OUTLINE_UNKNOWN"
    assert SALES in r["message"] and "人力" not in r["message"]
    r = await wang.trial(422, type="Kpi", dataset=SALES, metrics=["利润"])
    assert "毛利" in r["message"]
    r = await wang.trial(422, type="Bar", dataset=SALES, metrics=["毛利"], dims=["省份"])
    assert "大区" in r["message"]


async def test_private_datasets_need_a_grant(wang: Chat) -> None:
    r = await wang.ask("GET", "/dataset", 403, params={"dataset": "人力"})
    assert r["code"] == "NO_DATA_PERMISSION"
    await wang.trial(403, type="Kpi", dataset="人力", metrics=["人力成本"])


async def test_trial_answers_with_real_rows(wang: Chat) -> None:
    out = await wang.trial(type="Bar", dataset=SALES, metrics=["销售额"], dims=["大区"], range="ly")
    assert out["tried"] is True and out["columns"] == ["大区", "销售额"]
    assert out["period"] == "去年"
    assert [r[0] for r in out["sample"]] == ["华东", "华南"]
    kpi = await wang.trial(
        type="Kpi", dataset=SALES, metrics=["销售额"], start="2026-01", end="2026-03", compare="yoy"
    )
    assert kpi["period"] == "2026-01 ~ 2026-03"
    assert kpi["before"][0][0] < kpi["sample"][0][0]
    assert "period" not in await wang.trial(type="Kpi", dataset=SALES, metrics=["销售额"])


async def test_trial_where_uses_values_that_exist(wang: Chat) -> None:
    ask = {"type": "Kpi", "dataset": SALES, "metrics": ["订单数"]}
    every = await wang.trial(**ask)
    east = await wang.trial(**ask, where=[{"field": "大区", "values": ["华东"]}])
    rest = await wang.trial(**ask, where=[{"field": "大区", "values": ["华东"], "exclude": True}])
    assert east["sample"][0][0] + rest["sample"][0][0] == every["sample"][0][0]
    r = await wang.trial(422, **ask, where=[{"field": "大区", "values": ["华冬"]}])
    assert r["code"] == "OUTLINE_UNKNOWN" and "华东" in r["message"]


@pytest.mark.parametrize(
    ("over", "code"),
    [
        ({"range": "ly", "start": "2026-01"}, "OUTLINE_UNCLEAR"),
        ({"range": "l14"}, "OUTLINE_UNKNOWN"),
        ({"start": "2026-13"}, "OUTLINE_UNCLEAR"),
        ({"start": "2026-05", "end": "2026-01"}, "OUTLINE_UNCLEAR"),
        ({"type": "Pie"}, "OUTLINE_BAD_CHART"),
        ({"grain": "month"}, "OUTLINE_UNCLEAR"),
        ({"sort": {"by": "毛利"}}, "OUTLINE_UNCLEAR"),
        ({"type": "Table", "compare": "yoy"}, "OUTLINE_BAD_CHART"),
        ({"top": 5}, "OUTLINE_BAD_CHART"),
    ],
)
async def test_trial_refuses_what_makes_no_sense(wang: Chat, over: Any, code: str) -> None:
    ask = {"type": "Kpi", "dataset": SALES, "metrics": ["销售额"], **over}
    assert (await wang.trial(422, **ask))["code"] == code


async def test_no_data_is_not_a_failure_and_failure_is_not_no_data(shop: Env, wang: Chat) -> None:
    ask = {"type": "Bar", "dataset": SALES, "metrics": ["销售额"], "dims": ["大区"]}
    empty = await wang.trial(**ask, start="2030-01", end="2030-02")
    assert empty["tried"] is True and empty["rows"] == 0
    r = await shop.http.get("/v1/connections", headers=shop.as_(shop.lina))
    conn = r.json()[0]
    with TenantScope.enter(TENANT):
        async with shop.rp.sessions() as session:
            row = await shop.rp.connections(session).repo.get(UUID(conn["conn_uuid"]))
            row.status = "revoked"
            await session.commit()
    failed = await wang.trial(**ask, range="lm")
    assert failed["tried"] is False and failed["why_not"] and "rows" not in failed


async def test_create_makes_a_draft_the_page_can_open(shop: Env, wang: Chat, lina: Chat) -> None:
    made = await wang.create()
    assert made["saved"] is True and made["already"] is False
    assert made["state"] == "draft" and made["problems"] == [] and made["private_datasets"] == []
    assert made["link"].startswith("https://atlas.test/report-ui/dashboards/")
    assert made["edit_link"] == made["link"] + "/edit"
    assert all(c["data"]["tried"] for c in made["charts"])
    assert chart(made, "渠道毛利")["sort"] == {"by": "毛利", "desc": True}
    assert chart(made, "各大区销售额")["grain"] == "month"
    assert chart(made, "销售额合计")["data"]["before"]
    page = await wang.page(made["link"])
    assert [c["view"]["type"] for c in page["charts"]] == ["Kpi", "Line", "Bar"]
    assert [c["width"] for c in page["charts"]] == [3, 6, 6]
    assert page["version"] == made["rev"]
    assert page["filters"][0]["props"] == {"grain": "month", "default": "ytd"}
    assert page["filters"][1]["field_code"] == "region"
    assert page["filters"][1]["props"] == {"mode": "multi", "allow_all": True, "default": []}
    await lina.read(status=404)


async def test_the_same_request_twice_makes_one_dashboard(shop: Env, wang: Chat) -> None:
    first = await wang.create(filters=[{**MONTHS, "except_charts": ["渠道毛利"]}])
    again = await wang.create(filters=[{**MONTHS, "except_charts": ["渠道毛利"]}])
    assert again["saved"] is True and again["already"] is True
    assert again["link"] == first["link"] and again["rev"] == first["rev"]
    other = await wang.create(charts=[TOTAL])
    assert other["saved"] is False and other["reason"] == "name_taken"
    assert other["link"] == first["link"]
    assert len((await wang.find("销售月报"))["dashboards"]) == 1


async def test_chart_titles_have_to_differ(wang: Chat) -> None:
    r = await wang.create(422, charts=[TOTAL, {**RANK, "title": "销售额 合计"}])
    assert r["code"] == "OUTLINE_UNCLEAR"
    assert (await wang.find())["dashboards"] == []


async def test_update_changes_only_what_was_said(wang: Chat) -> None:
    made = await wang.create(description="每月看一次")
    before = await wang.page(made["link"])
    out = await wang.update(
        made["rev"],
        charts=[{"title": "渠道毛利", "type": "Pie", "width": "third", "new_title": "毛利构成"}],
        add_charts=[{**RANK, "title": "大区订单", "metrics": ["订单数"], "dims": ["大区"]}],
        remove_charts=["销售额合计"],
        order=["大区订单", "毛利构成", "各大区销售额"],
    )
    assert out["saved"] is True and out["rev"] == made["rev"] + 1
    assert [c["title"] for c in out["charts"]] == ["大区订单", "毛利构成", "各大区销售额"]
    assert "data" in chart(out, "毛利构成") and "data" not in chart(out, "各大区销售额")
    after = await wang.page(made["link"])
    assert (after["name"], after["group"], after["description"]) == (
        "销售月报",
        "经营",
        "每月看一次",
    )
    assert after["filters"] == before["filters"]
    was = {c["title"]: c for c in before["charts"]}
    now = {c["title"]: c for c in after["charts"]}
    assert now["各大区销售额"]["query"] == was["各大区销售额"]["query"]
    assert now["毛利构成"]["chart_uuid"] == was["渠道毛利"]["chart_uuid"]
    assert now["毛利构成"]["query"] == was["渠道毛利"]["query"]
    assert now["毛利构成"]["width"] == 4


async def test_update_keeps_what_only_the_page_can_set(shop: Env, wang: Chat) -> None:
    made = await wang.create(charts=[TREND], filters=[])
    page = await wang.page(made["link"])
    metric = page["charts"][0]["query"]["metrics"][0]
    page["charts"][0]["view"]["metric_props"] = {metric: {"digits": 1}}
    page["charts"][0]["view"]["options"] = {"refs": [{"value": 9}], "legend": "right"}
    page["charts"][0]["card_style"] = {"background": "#fff"}
    keep = ("name", "group", "description", "style", "charts", "filters")
    r = await shop.http.put(
        f"/v1/dashboards/{page['dashboard_uuid']}",
        json={**{k: page[k] for k in keep}, "version": page["version"]},
        headers=shop.as_(shop.wang),
    )
    assert r.status_code == 200, r.text
    rev = made["rev"] + 1
    await wang.update(rev, charts=[{"title": TREND["title"], "dims": ["统计月份"]}])
    kept = (await wang.page(made["link"]))["charts"][0]
    assert kept["view"]["metric_props"] == {metric: {"digits": 1}}
    assert kept["view"]["options"] == {"refs": [{"value": 9}], "legend": "right"}
    assert kept["card_style"] == {"background": "#fff"}
    await wang.update(
        rev + 1, charts=[{"title": TREND["title"], "type": "Column", "metrics": ["毛利"]}]
    )
    moved = (await wang.page(made["link"]))["charts"][0]
    assert moved["view"]["options"] == {"legend": "right"}
    assert moved["view"]["metric_props"] == {}


async def test_sort_follows_the_metric_it_was_about(wang: Chat) -> None:
    table = {
        "title": "明细",
        "type": "Table",
        "dataset": SALES,
        "metrics": ["销售额", "毛利"],
        "dims": ["大区"],
        "sort": {"by": "毛利"},
    }
    made = await wang.create(charts=[table], filters=[])
    out = await wang.update(
        made["rev"], charts=[{"title": "明细", "metrics": ["毛利", "成本", "销售额"]}]
    )
    assert chart(out, "明细")["sort"] == {"by": "毛利", "desc": True}
    out = await wang.update(out["rev"], charts=[{"title": "明细", "metrics": ["成本"]}])
    assert "sort" not in chart(out, "明细")


async def test_nothing_changed_keeps_the_version(wang: Chat) -> None:
    made = await wang.create()
    out = await wang.update(made["rev"], name="销售月报")
    assert out["saved"] is True and out["rev"] == made["rev"]


async def test_an_old_rev_is_not_saved_over(wang: Chat) -> None:
    made = await wang.create()
    await wang.update(made["rev"], description="别人改的")
    out = await wang.update(made["rev"], description="我改的")
    assert out["saved"] is False and out["reason"] == "changed"
    assert out["description"] == "别人改的" and out["rev"] == made["rev"] + 1


async def test_a_change_while_checking_is_not_saved_over(
    shop: Env, wang: Chat, monkeypatch: pytest.MonkeyPatch
) -> None:
    from atlas_report.outline.values import Values

    made = await wang.create()
    named, raced = Values.named, False

    async def meanwhile(self: Values, *args: Any) -> Any:
        nonlocal raced
        out = await named(self, *args)
        if not raced:
            raced = True
            await wang.update(made["rev"], description="页面上刚改的")
        return out

    monkeypatch.setattr(Values, "named", meanwhile)
    where = [{"field": "大区", "values": ["华东"]}]
    out = await wang.update(made["rev"], charts=[{"title": "渠道毛利", "where": where}])
    assert out["saved"] is False and out["reason"] == "changed"
    assert out["description"] == "页面上刚改的"
    assert "where" not in chart(await wang.read(), "渠道毛利")


async def test_a_published_dashboard_changes_only_when_said(wang: Chat, lina: Chat) -> None:
    made = await wang.create()
    out = await wang.publish(made["rev"])
    assert out["published"] is True and out["state"] == "published"
    assert (await lina.read())["can_edit"] is True
    rev = out["rev"]
    held = await wang.update(rev, description="新说明")
    assert held["saved"] is False and held["reason"] == "is_published"
    assert held["description"] is None
    done = await wang.update(rev, description="新说明", change_published=True)
    assert done["saved"] is True and done["state"] == "published"
    assert (await lina.read())["description"] == "新说明"


async def test_publish_only_what_the_user_saw(wang: Chat) -> None:
    made = await wang.create()
    await wang.update(made["rev"], description="后来改的")
    out = await wang.publish(made["rev"])
    assert out["published"] is False and out["reason"] == "changed"
    out = await wang.publish(out["rev"])
    assert out["published"] is True and out["already"] is False
    again = await wang.publish(made["rev"])
    assert again["published"] is True and again["already"] is True


async def test_a_dashboard_with_problems_is_not_published(shop: Env, wang: Chat) -> None:
    made = await wang.create()
    ds = next(
        d
        for d in (await shop.http.get("/v1/datasets", headers=shop.as_(shop.lina))).json()["items"]
        if d["name"] == SALES
    )
    with TenantScope.enter(TENANT):
        async with shop.rp.sessions() as session:
            row = await shop.rp.datasets(session).get(UUID(ds["dataset_uuid"]))
            row.schema_missing = ["channel"]
            await session.commit()
    out = await wang.publish(made["rev"])
    assert out["published"] is False and out["reason"] == "has_problems"
    assert [p["chart"] for p in out["problems"]] == ["渠道毛利"]
    out = await wang.update(made["rev"], remove_charts=["渠道毛利"])
    assert (await wang.publish(out["rev"]))["published"] is True


async def test_only_the_owner_and_managers_can_edit(shop: Env, wang: Chat, lina: Chat) -> None:
    made = await lina.create()
    await lina.publish(made["rev"])
    seen = await wang.read()
    assert seen["can_edit"] is False
    r = await wang.update(seen["rev"], 403, description="x", change_published=True)
    assert r["code"] == "DASHBOARD_FORBIDDEN"
    zhang = Chat(shop, shop.zhang)
    out = await zhang.update(seen["rev"], description="管理员改的", change_published=True)
    assert out["saved"] is True


async def test_private_datasets_are_pointed_out(shop: Env, lina: Chat, wang: Chat) -> None:
    people = {"title": "人力成本", "type": "Kpi", "dataset": "人力", "metrics": ["人力成本"]}
    made = await lina.create(charts=[TOTAL, people], filters=[])
    assert made["private_datasets"] == ["人力"]
    await lina.publish(made["rev"])
    seen = await wang.read(data=True)
    assert chart(seen, "销售额合计")["data"]["tried"] is True
    assert chart(seen, "人力成本")["data"]["tried"] is False
    assert "人力" in chart(seen, "人力成本")["data"]["why_not"]


async def test_filters_follow_the_same_label_in_other_datasets(shop: Env, lina: Chat) -> None:
    conn = (await shop.add_dw(name="另一个"))["conn_uuid"]
    ds = await shop.add_dataset(conn, "dws_hr_cost_m", name="编制", visibility="public")
    keep = ("code", "label", "kind", "hidden", "order_by")
    fields = [{k: f[k] for k in keep} for f in ds["fields"]]
    next(f for f in fields if f["code"] == "dept")["label"] = "大区"
    head = {k: ds[k] for k in ("name", "version", "time_field", "time_grain")}
    r = await shop.http.put(
        f"/v1/datasets/{ds['dataset_uuid']}",
        json={**head, "fields": fields},
        headers=shop.as_(shop.lina),
    )
    assert r.status_code == 200, r.text
    people = {
        "title": "人数",
        "type": "Bar",
        "dataset": "编制",
        "metrics": ["期末人数"],
        "dims": ["大区"],
    }
    made = await lina.create(charts=[TOTAL, people], filters=[BOARD["filters"][1]])
    page = await lina.page(made["link"])
    ids = {c["title"]: c["chart_uuid"] for c in page["charts"]}
    assert page["filters"][0]["links"] == {ids["人数"]: "dept"}
    out = await lina.update(
        made["rev"],
        charts=[{"title": "人数", "dataset": SALES, "metrics": ["订单数"], "dims": ["大区"]}],
    )
    assert (await lina.page(made["link"]))["filters"][0]["links"] == {}
    out = await lina.update(out["rev"], add_charts=[{**people, "title": "人数二"}])
    page = await lina.page(made["link"])
    ids = {c["title"]: c["chart_uuid"] for c in page["charts"]}
    assert page["filters"][0]["links"] == {ids["人数二"]: "dept"}


async def test_filters_can_be_added_changed_and_removed(wang: Chat) -> None:
    made = await wang.create(filters=[])
    out = await wang.update(
        made["rev"],
        filters=[
            {**MONTHS, "start": "2026-01", "end": "2026-06", "except_charts": ["渠道毛利"]},
            {"title": "渠道", "kind": "dimension", "field": "渠道", "values": ["直销"]},
        ],
    )
    when, channel = out["filters"]
    assert when["default"] == "2026-01 ~ 2026-06" and when["except_charts"] == ["渠道毛利"]
    assert channel["default"] == "直销" and channel["field"] == "渠道"
    assert chart(out, "渠道毛利")["filters_off"][0]["filter"] == "时间"
    out = await wang.update(
        out["rev"],
        filters=[{**MONTHS, "range": "lm", "except_charts": []}],
        remove_filters=["渠道"],
    )
    assert [f["title"] for f in out["filters"]] == ["时间"]
    assert out["filters"][0]["default"] == "上个月" and "except_charts" not in out["filters"][0]
    assert (await wang.update(out["rev"], 422, remove_filters=["渠道"]))["code"] == (
        "OUTLINE_UNKNOWN"
    )


async def test_mixed_grains_ask_which_one(wang: Chat) -> None:
    output = {
        "title": "产量",
        "type": "Column",
        "dataset": "生产",
        "metrics": ["产量"],
        "dims": ["生产日期"],
    }
    r = await wang.create(422, charts=[TOTAL, output], filters=[MONTHS])
    assert r["code"] == "OUTLINE_UNCLEAR"
    made = await wang.create(charts=[TOTAL, output], filters=[{**MONTHS, "grain": "day"}])
    assert made["filters"][0]["default"] == "近 14 天"
    assert chart(made, "产量")["grain"] == "day"
    assert chart(made, "销售额合计")["filters_off"][0]["reason"]


async def test_order_has_to_name_every_chart(wang: Chat) -> None:
    made = await wang.create()
    r = await wang.update(made["rev"], 422, order=["渠道毛利"])
    assert r["code"] == "OUTLINE_UNCLEAR" and "销售额合计" in r["message"]


async def test_charts_with_the_same_title_can_be_told_apart(shop: Env, wang: Chat) -> None:
    made = await wang.create(charts=[TOTAL], filters=[])
    page = await wang.page(made["link"])
    one = page["charts"][0]
    rest = {k: one[k] for k in ("query", "view", "width", "height")}
    charts = [one, {**rest, "title": one["title"]}, {**rest, "title": ""}]
    r = await shop.http.put(
        f"/v1/dashboards/{page['dashboard_uuid']}",
        json={"name": page["name"], "charts": charts, "version": page["version"]},
        headers=shop.as_(shop.wang),
    )
    assert r.status_code == 200, r.text
    seen = await wang.read()
    titles = [c["title"] for c in seen["charts"]]
    assert titles == ["销售额合计（第 1 张）", "销售额合计（第 2 张）", "未命名的第 3 张"]
    out = await wang.update(seen["rev"], remove_charts=[titles[1], titles[2]])
    assert [c["title"] for c in out["charts"]] == ["销售额合计"]


async def test_two_dashboards_with_one_name_need_the_link(wang: Chat, lina: Chat) -> None:
    mine, theirs = await wang.create(), await lina.create()
    await lina.publish(theirs["rev"])
    r = await wang.read(status=422)
    assert r["code"] == "OUTLINE_UNCLEAR"
    assert mine["link"] in r["message"] and theirs["link"] in r["message"]
    assert (await wang.read(theirs["link"]))["owner"] == "李娜"
    assert (await wang.read(mine["edit_link"]))["owner"] == "王磊"


async def test_presets_can_be_read_but_not_changed(shop: Env, lina: Chat) -> None:
    made = await lina.create()
    with TenantScope.enter(TENANT):
        async with shop.rp.sessions() as session:
            d = await shop.rp.dashboards(session).repo.get(UUID(made["link"].rsplit("/", 1)[-1]))
            d.preset, d.status = "demo", "published"
            await session.commit()
    seen = await lina.read()
    assert seen["can_edit"] is False
    r = await lina.update(seen["rev"], 403, description="x", change_published=True)
    assert r["code"] == "PRESET_READONLY"


async def test_slow_charts_do_not_hold_up_the_answer(
    shop: Env, wang: Chat, monkeypatch: pytest.MonkeyPatch
) -> None:
    from atlas_report.outline import samples

    going = asyncio.Event()
    quick = samples.read

    async def slow(query: Any, caller: Any, q: Any, *rest: Any, **kw: Any) -> Any:
        if q.dims:
            await going.wait()
        return await quick(query, caller, q, *rest, **kw)

    monkeypatch.setattr(samples, "_WAIT_S", 0.3)
    monkeypatch.setattr(samples, "read", slow)
    made = await wang.create()
    assert made["saved"] is True
    assert chart(made, "销售额合计")["data"]["tried"] is True
    late = chart(made, "渠道毛利")["data"]
    assert late["tried"] is False and late["why_not"]
    going.set()


async def test_only_people_can_use_it(shop: Env) -> None:
    headers = {**shop.as_(shop.wang), "X-Auth-Uid": shop.lina.uid}
    r = await shop.http.get("/v1/outlines/search", headers=headers)
    assert r.status_code == 403 and r.json()["code"] == "PEOPLE_ONLY"
    r = await shop.http.get(
        "/v1/outlines/search", headers={**shop.as_(shop.wang), "X-Auth-Uid": shop.wang.uid}
    )
    assert r.status_code == 200


def _values(rows: list[Any], *, more: bool = False) -> Any:
    from types import SimpleNamespace

    from atlas_report.outline.values import Values

    asked: list[Any] = []

    async def run(_: Any, q: Any) -> Any:
        asked.append(q)
        hits = [x for x in rows if not q.filters or x in q.filters[0].values]
        return SimpleNamespace(rows=[[x] for x in hits[: q.limit]], truncated=more)

    return Values(None, SimpleNamespace(run=run)), asked  # type: ignore[arg-type]


async def test_values_keep_the_type_the_column_has() -> None:
    from types import SimpleNamespace

    v: Any = SimpleNamespace(
        defn=SimpleNamespace(dataset_uuid=UUID(int=1)), shown=lambda code: code
    )
    f: Any = SimpleNamespace(code="flag")
    values, asked = _values([True, False, "VIP"])
    assert await values.named(v, f, ["true", "vip", "true"]) == [True, "VIP"]
    assert len(asked) == 1
    values, asked = _values([f"店{i}" for i in range(500)], more=True)
    assert await values.named(v, f, ["店3", "店456"]) == ["店3", "店456"]
    assert [q.limit for q in asked] == [200, 1]


async def test_unknown_parameters_are_refused(wang: Chat) -> None:
    await wang.trial(422, type="Kpi", dataset=SALES, metrics=["销售额"], filters=[])
    await wang.create(422, charts=[{**TOTAL, "color": "red"}])
