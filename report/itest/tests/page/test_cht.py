from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

import pytest
from atlas_itest.browser import PageProblems, Screens, button, choose, toast
from atlas_itest.walk import quiet
from conftest import MANAGER, Lab, card, slot, time_filter
from playwright.sync_api import Page, Response, expect
from warehouse import Warehouse

Ui = Callable[[str, str], Page]
Watch = Callable[..., PageProblems]
AMOUNT = "订单额"
RECENT = "order_date >= current_date - 29 AND order_date < current_date + 1"
EARLIER = "order_date >= current_date - 59 AND order_date < current_date - 29"
LIMIT_S = 5
SLACK_S = 6


def orders(lab: Lab, who: str, conn: str, table: str = "orders") -> dict[str, Any]:
    made = lab.dataset(who, table, table=table, conn=conn, time_field="order_date")
    return lab.metric(who, made, AMOUNT, "SUM(amount)", "decimal")


class Asked:
    def __init__(self, page: Page) -> None:
        self.answers: list[dict[str, Any]] = []
        page.on("response", self._keep)

    def _keep(self, response: Response) -> None:
        if response.url.endswith("/report/v1/query") and response.ok:
            self.answers.append(response.json())

    @property
    def last(self) -> dict[str, Any]:
        return self.answers[-1]["result"]


def total(result: dict[str, Any]) -> float:
    return round(sum(float(r[-1] or 0) for r in result["rows"]), 2)


def kind(page: Page, name: str) -> None:
    page.locator(".rp-type").filter(has_text=name).click()
    page.wait_for_timeout(300)
    quiet(page)


def drawn(page: Page) -> None:
    body = page.locator("section.preview .rp-card-body")
    expect(body.locator("canvas").first).to_be_visible(timeout=20_000)
    page.wait_for_timeout(800)
    expect(body).not_to_contain_text("图表无法显示")


@pytest.mark.case("CHT-P01")
def test_cht_p01(lab: Lab, ui: Ui, watch: Watch, screens: Screens, warehouse: Warehouse) -> None:
    boss, maker = lab.person("甲报表管理员", MANAGER), lab.person("甲分析员")
    source = lab.connect(boss, "订单库", warehouse.passwords["reader"])
    ours = orders(lab, boss, source["conn_uuid"])
    board = lab.board(maker, "换着看", [], [time_filter(default="l30")], publish=False)
    want = warehouse.number(f"SELECT sum(amount) FROM orders WHERE {RECENT}")
    page = ui(maker, f"/editor/{board['dashboard_uuid']}/new?dataset={ours['dataset_uuid']}")
    watch(page)
    asked = Asked(page)
    kind(page, "折线图")
    choose(page, slot(page, "横轴"), "下单日期")
    expect(page.locator("section.preview")).to_contain_text("请选择「纵轴」")
    button(page, "保存").click()
    toast(page, "请选择「纵轴」")
    screens.take(page, "缺指标")
    assert lab.read(maker, board["dashboard_uuid"])["charts"] == []
    choose(page, slot(page, "纵轴"), AMOUNT)
    choose(page, slot(page, "系列"), "大区")
    quiet(page)
    drawn(page)
    assert {r[1] for r in asked.last["rows"]} == {"华东", "华南", "华北", "西部"}
    assert total(asked.last) == want
    screens.take(page, "折线图")
    for name in ("面积图", "柱状图"):
        kind(page, name)
        drawn(page)
        assert total(asked.last) == want
        screens.take(page, name)
    kind(page, "条形图")
    choose(page, slot(page, "分类"), "大区")
    quiet(page)
    drawn(page)
    assert (len(asked.last["rows"]), total(asked.last)) == (4, want)
    screens.take(page, "条形图")
    kind(page, "饼图")
    choose(page, slot(page, "分类"), "品类")
    quiet(page)
    drawn(page)
    assert (len(asked.last["rows"]), total(asked.last)) == (9, want)
    screens.take(page, "饼图")
    kind(page, "表格")
    expect(page.locator("section.preview")).to_contain_text("仅前 1000 行")
    page.locator(".ant-input-number-input[value='1000']").fill("2000")
    page.keyboard.press("Tab")
    page.wait_for_timeout(500)
    quiet(page)
    lines = page.locator("section.preview tbody tr.ant-table-row")
    expect(lines.first).to_be_visible()
    assert total(asked.last) == want
    screens.take(page, "表格")
    kind(page, "热力图")
    choose(page, slot(page, "横轴"), "品类")
    choose(page, slot(page, "纵轴"), "大区")
    quiet(page)
    drawn(page)
    assert (len(asked.last["rows"]), total(asked.last)) == (36, want)
    screens.take(page, "热力图")
    kind(page, "指标卡")
    page.locator(".rp-props").get_by_text("环比", exact=True).click()
    quiet(page)
    before = warehouse.number(f"SELECT sum(amount) FROM orders WHERE {EARLIER}")
    change = round((want - before) / before * 100, 1)
    assert float(asked.last["rows"][0][0]) == want
    assert float(asked.last["compare_rows"][0][0]) == before
    card_text = page.locator("section.preview .rp-kpi")
    sign = "+" if change > 0 else "−"
    expect(card_text).to_contain_text(f"{sign}{abs(change):.1f}%" if change else "持平")
    expect(card_text).to_contain_text("环比")
    screens.take(page, "指标卡对比")
    print(f"近 30 天 {want}，上一个 30 天 {before}，环比 {change}%")


@pytest.mark.case("CHT-P02")
def test_cht_p02(lab: Lab, ui: Ui, watch: Watch, screens: Screens, warehouse: Warehouse) -> None:
    boss, maker = lab.person("甲报表管理员", MANAGER), lab.person("甲分析员")
    password = warehouse.passwords["reader"]
    source = lab.connect(boss, "会超时的库", password, timeout_s=LIMIT_S)
    slow = orders(lab, boss, source["conn_uuid"], "slow_orders")
    fast = orders(lab, boss, source["conn_uuid"])
    charts = [
        lab.chart(slow, "慢的", dims=("region",), metric=AMOUNT),
        lab.chart(fast, "快的", dims=("region",), metric=AMOUNT),
    ]
    board = lab.board(maker, "有慢的图", charts)
    page = ui(maker, "/dashboards")
    watch(page)
    asked = Asked(page)
    began = time.monotonic()
    page.goto(page.url.replace("/dashboards", f"/dashboards/{board['dashboard_uuid']}"))
    lines = card(page, "快的").locator("tbody tr.ant-table-row")
    expect(lines).to_have_count(4, timeout=15_000)
    quick = time.monotonic() - began
    expect(card(page, "慢的").locator(".rp-spin")).to_be_visible()
    expect(card(page, "慢的")).to_contain_text("查询超时", timeout=20_000)
    slowly = time.monotonic() - began
    expect(card(page, "慢的")).to_contain_text("请添加筛选条件")
    screens.take(page, "查询超时")
    assert LIMIT_S <= slowly <= LIMIT_S + SLACK_S
    assert warehouse.running("slow_orders") == 0
    failed = [a for a in asked.answers if not a["ok"]]
    assert [a["failure"]["code"] for a in failed] == ["TIMEOUT"]
    retry = card(page, "慢的").get_by_text("重试", exact=True).count()
    button(page, "刷新数据").click()
    expect(card(page, "慢的").locator(".rp-spin")).to_be_visible()
    expect(card(page, "慢的")).to_contain_text("查询超时", timeout=20_000)
    expect(lines).to_have_count(4)
    assert warehouse.running("slow_orders") == 0
    screens.take(page, "再查一次还是超时")
    print(f"快的 {quick:.1f} 秒，慢的 {slowly:.1f} 秒；失败的图上「重试」{retry} 个")


@pytest.mark.case("CHT-P03")
def test_cht_p03(lab: Lab, ui: Ui, watch: Watch, screens: Screens, warehouse: Warehouse) -> None:
    boss, maker = lab.person("甲报表管理员", MANAGER), lab.person("甲分析员")
    source = lab.connect(boss, "窄的库", warehouse.passwords["reader"], max_concurrent=2)
    ours = orders(lab, boss, source["conn_uuid"], "second_orders")
    charts = [lab.chart(ours, f"第 {n} 张", dims=("region",), metric=AMOUNT) for n in range(1, 13)]
    for n, one in enumerate(charts):
        one["query"]["limit"] = 100 + n
        one["width"], one["height"] = 3, 200
    board = lab.board(maker, "十二张图", charts)
    page = ui(maker, "/dashboards")
    watch(page)
    asked = Asked(page)
    with warehouse.sampling("second_orders", 24) as samples:
        time.sleep(3)
        began = time.monotonic()
        page.goto(page.url.replace("/dashboards", f"/dashboards/{board['dashboard_uuid']}"))
        waiting = page.locator(".rp-card").filter(has_text="排队中")
        expect(waiting.first).to_be_visible(timeout=15_000)
        shown = page.locator(".rp-card").filter(has=page.locator("tbody tr.ant-table-row"))
        some = shown.count()
        screens.take(page, "一部分在排队")
        expect(shown).to_have_count(12, timeout=40_000)
        took = time.monotonic() - began
    screens.take(page, "全部出来")
    expect(waiting).to_have_count(0)
    busy = len([a for a in asked.answers if not a["ok"] and a["failure"]["code"] == "BUSY"])
    assert all(a["ok"] or a["failure"]["code"] == "BUSY" for a in asked.answers)
    assert samples.seen
    assert max(samples.seen) <= 2
    print(
        f"{took:.1f} 秒全部出来，排队时已经出来 {some} 张，答「排队中」{busy} 次，"
        f"采样 {len(samples.seen)} 次、同时在跑最多 {max(samples.seen)} 条"
    )
