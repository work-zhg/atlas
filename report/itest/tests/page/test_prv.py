from __future__ import annotations

import re
from collections.abc import Callable

import pytest
from atlas_itest.browser import PageProblems, Screens, button, choose, row, search, toast
from atlas_itest.kit import UC, until
from atlas_itest.walk import quiet
from conftest import API, DATA_CODE, MANAGER, Lab, card
from playwright.sync_api import Page, expect

Ui = Callable[[str, str], Page]
Watch = Callable[..., PageProblems]
NO_ACCESS = "无查看权限"


@pytest.mark.case("PRV-P01")
def test_prv_p01(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    boss, maker, peer = (
        lab.person("甲报表管理员", MANAGER),
        lab.person("甲分析员"),
        lab.person("甲同事"),
    )
    public, private = lab.dataset(boss, "表更新"), lab.dataset(boss, "订单", "private")
    _grant(lab, boss, maker, private)
    until(lambda: _readable(lab, maker, private["dataset_uuid"]), 330, 5)
    charts = [lab.chart(private, "订单图"), lab.chart(public, "公开图")]
    board = lab.board(maker, "含私有数据", charts)
    page = ui(peer, f"/dashboards/{board['dashboard_uuid']}")
    watch(page)
    closed = card(page, "订单图")
    expect(closed.get_by_text(NO_ACCESS)).to_be_visible()
    expect(closed).to_contain_text(boss)
    expect(card(page, "公开图").locator("tbody tr.ant-table-row")).to_have_count(2)
    screens.take(page, "没有权限的图")
    query = {
        "dashboard": board["dashboard_uuid"],
        "chart": board["charts"][0]["chart_uuid"],
        "filters": {},
    }
    denied = lab.api(peer).post(f"{API}/query", query)
    assert (denied["ok"], denied["failure"]["code"]) == (False, "NO_PERMISSION")
    assert "rows" not in str(denied)
    page.goto(f"{page.url.split('/dashboards/')[0]}/datasets")
    search(page, "搜索名称、描述、表名", private["name"])
    line = row(page, private["name"])
    expect(line).to_have_count(1)
    expect(line.locator(".ant-tag svg")).to_have_count(1)
    screens.take(page, "带锁的数据集")
    choose(page, page.locator(".ant-select").filter(has_text="全部可见范围"), "我可查看")
    expect(row(page, private["name"])).to_have_count(0)
    search(page, "搜索名称、描述、表名", public["name"])
    expect(row(page, public["name"])).to_have_count(1)
    own = lab.board(peer, "同事自己的", [], publish=False)
    page.goto(
        f"{page.url.split('/datasets')[0]}/editor/{own['dashboard_uuid']}/new",
    )
    quiet(page)
    source = page.locator("section").first.locator(".ant-select").first
    source.click()
    page.keyboard.type(private["name"])
    page.wait_for_timeout(1500)
    options = page.locator(".ant-select-dropdown:not(.ant-select-dropdown-hidden)").last
    expect(options.get_by_text(private["name"])).to_have_count(0)
    _grant(lab, boss, peer, private)
    page.goto(f"{page.url.split('/editor/')[0]}/dashboards/{board['dashboard_uuid']}")

    def opened() -> bool:
        page.reload()
        quiet(page)
        return card(page, "订单图").locator("tbody tr.ant-table-row").count() == 2

    print(f"授权以后 {until(opened, 330, 5):.0f} 秒看得到")
    screens.take(page, "授权以后")
    acl = lab.rows(
        "SELECT a.id FROM uc_data_acl a JOIN uc_data_object o ON o.uuid = a.data_object_uuid"
        " WHERE o.data_id = %(d)s AND a.user_uuid = %(u)s",
        "atlas_usercenter",
        d=private["dataset_uuid"],
        u=lab[peer].id,
    )
    assert len(acl) == 1


def _readable(lab: Lab, who: str, dataset: str) -> bool:
    return lab.api(who).get(f"{API}/datasets/{dataset}")["readable"]


def _grant(lab: Lab, boss: str, peer: str, dataset: dict[str, str]) -> None:
    found = lab.api(boss).get(f"{UC}/data", data_code=DATA_CODE, q=dataset["name"])
    (data,) = [d for d in found["items"] if d["data_id"] == dataset["dataset_uuid"]]
    body = {"level": "READ", "subjects": [{"type": "user", "id": lab[peer].id}]}
    lab.api(boss).post(f"{UC}/data/{data['id']}/acl", body)


@pytest.mark.case("PRV-P02")
def test_prv_p02(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    owner, boss = lab.person("另一个报表管理员", MANAGER), lab.person("甲报表管理员", MANAGER)
    dataset = lab.dataset(owner, "订单", "private")
    page = ui(boss, f"/datasets/{dataset['dataset_uuid']}")
    watch(page)
    expect(page.get_by_text(NO_ACCESS).first).to_be_visible()
    label = row(page, "table_title").locator("input").first
    expect(label).to_have_value("表中文名")
    page.get_by_role("tab", name="指标").click()
    expect(page.locator(".ant-tabs-tabpane-active tbody tr.ant-table-row")).to_have_count(1)
    page.get_by_role("tab", name="数据预览").click()
    pane = page.locator(".ant-tabs-tabpane-active")
    expect(pane.get_by_text(NO_ACCESS)).to_be_visible()
    expect(pane.locator("tbody")).to_have_count(0)
    screens.take(page, "没有权限的数据预览")
    page.get_by_role("tab", name="字段").click()
    label.fill("主题表")
    button(page, "保存").click()
    toast(page, "字段已保存")
    seen = lab.api(boss).post(f"{API}/query/preview", {"dataset": dataset["dataset_uuid"]})
    assert (seen["ok"], seen["failure"]["code"]) == (False, "NO_PERMISSION")
    assert "rows" not in seen


@pytest.mark.case("PRV-P03")
def test_prv_p03(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    boss, peer = lab.person("甲报表管理员", MANAGER), lab.person("甲同事")
    dataset = lab.dataset(boss, "表更新")
    board = lab.board(boss, "先公开后私有", [lab.chart(dataset, "明细")])
    seen = ui(peer, f"/dashboards/{board['dashboard_uuid']}")
    watch(seen)
    lines = card(seen, "明细").locator("tbody tr.ant-table-row")
    expect(lines).to_have_count(2)
    page = ui(boss, f"/datasets/{dataset['dataset_uuid']}")

    def switch(to: str) -> None:
        page.get_by_role("tab", name="可见范围").click()
        page.get_by_role("radio", name=re.compile(to)).click()
        ask = page.locator(".ant-modal-confirm").last
        button(ask, "确定").click()
        toast(page, f"已设为{to}")

    switch("私有")
    seen.reload()
    quiet(seen)
    expect(card(seen, "明细").get_by_text(NO_ACCESS)).to_be_visible()
    expect(lines).to_have_count(0)
    screens.take(seen, "改成私有以后")
    page.wait_for_timeout(3500)
    switch("公开")
    seen.reload()
    quiet(seen)
    expect(lines).to_have_count(2)
    kept = "SELECT visibility FROM rp_dataset WHERE dataset_uuid = %(d)s"
    assert lab.rows(kept, d=dataset["dataset_uuid"]) == [{"visibility": "public"}]
    assert lab.objects(dataset["dataset_uuid"]) == []
