from __future__ import annotations

import re
from collections.abc import Callable

import pytest
from atlas_itest.browser import (
    PageProblems,
    Screens,
    button,
    choose,
    dialog,
    menu_item,
    row,
    row_action,
    search,
    toast,
)
from atlas_itest.walk import quiet
from conftest import COUNT, MANAGER, USAGE, Lab, card
from playwright.sync_api import Locator, Page, expect

Ui = Callable[[str, str], Page]
Watch = Callable[..., PageProblems]
KEPT = ("call_count", "cost")


def confirm(page: Page, ok: str) -> Locator:
    box = page.locator(".ant-modal-confirm").last
    expect(box).to_be_visible()
    button(box, ok).click()
    return box


def wizard(page: Page, lab: Lab, name: str) -> Locator:
    button(page, "新建数据集").click()
    box = dialog(page, "新建数据集")
    search(page, "搜索表名、注释", "用量")
    line = box.locator(".rp-ds-row")
    expect(line).to_have_count(1)
    expect(line).to_contain_text("模型用量日汇总")
    line.click()
    button(box, "下一步").click()
    picks = box.locator("tbody tr.ant-table-row")
    expect(picks.first).to_be_visible(timeout=20_000)
    for at in range(picks.count()):
        tick = picks.nth(at).get_by_role("checkbox")
        if tick.count() and not any(f"SUM({k})" in picks.nth(at).inner_text() for k in KEPT):
            tick.uncheck()
    expect(box.get_by_role("radio", name="按日")).to_be_checked()
    button(box, "下一步").click()
    box.locator("input[maxlength='100']").fill(name)
    expect(box.get_by_role("radio", name=re.compile("私有"))).to_be_checked()
    button(box, "创建").click()
    return box


@pytest.mark.case("DST-P01")
def test_dst_p01(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    boss = lab.person("甲报表管理员", MANAGER)
    page = ui(boss, "/datasets")
    watch(page, "返回 409")
    name = lab.named("订单")
    wizard(page, lab, name)
    toast(page, "已创建")
    page.wait_for_url(re.compile(r"/datasets/[0-9a-f-]+$"))
    dataset = page.url.rsplit("/", 1)[1]
    quiet(page)
    expect(row(page, "call_count").locator("input").first).to_have_value("调用次数")
    screens.take(page, "字段")
    page.get_by_role("tab", name="指标").click()
    metrics = page.locator(".ant-tabs-tabpane-active tbody tr.ant-table-row")
    expect(metrics).to_have_count(len(KEPT))
    screens.take(page, "指标")
    (kept,) = lab.rows("SELECT * FROM rp_dataset WHERE dataset_uuid = %(d)s", d=dataset)
    assert (kept["source"], kept["visibility"], kept["time_grain"]) == ("table", "private", "day")
    assert str(kept["created_by"]) == lab[boss].id
    fields = lab.rows("SELECT code FROM rp_dataset_field WHERE dataset_uuid = %(d)s", d=dataset)
    assert len(fields) == len(kept["schema_snapshot"])
    assert len(lab.objects(dataset)) == 1
    page.get_by_role("link", name="数据集").first.click()
    quiet(page)
    box = wizard(page, lab, name)
    toast(page, f"数据集「{name}」已存在")
    screens.take(page, "重名")
    expect(box.locator("input[maxlength='100']")).to_have_value(name)


@pytest.mark.case("DST-P02")
def test_dst_p02(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    boss = lab.person("甲报表管理员", MANAGER)
    dataset = lab.dataset(boss, "表更新")
    board = lab.board(boss, "用到它的", [lab.chart(dataset, "明细")])
    page = ui(boss, f"/datasets/{dataset['dataset_uuid']}")
    watch(page, "返回 422")
    label = row(page, "table_title").locator("input").first
    label.fill("表名")
    expect(page.get_by_text("有未保存的修改")).to_be_visible()
    button(page, "保存").click()
    toast(page, "字段显示名「表名」重复")
    screens.take(page, "显示名重复")
    label.fill("主题表")
    button(page, "保存").click()
    toast(page, "字段已保存")
    other = ui(boss, f"/dashboards/{board['dashboard_uuid']}")
    head = card(other, "明细").locator("thead")
    expect(head).to_contain_text("主题表")
    expect(card(other, "明细").locator("tbody tr.ant-table-row")).to_have_count(2)
    screens.take(other, "看板上的新名字")
    row(page, "table_name").get_by_role("switch").click()
    button(page, "保存").click()
    toast(page, "字段已保存")
    chart = board["charts"][0]["chart_uuid"]
    other.goto(other.url.replace("/dashboards/", "/editor/") + f"/{chart}")
    quiet(other)
    dims = other.locator(".rp-field-item")
    expect(dims.filter(has_text="主题表")).to_have_count(1)
    expect(dims.filter(has_text=re.compile("^Ab表名"))).to_have_count(0)
    screens.take(other, "隐藏以后的图表编辑器")
    kept = {
        f["code"]: (f["label"], f["hidden"])
        for f in lab.rows(
            "SELECT code, label, hidden FROM rp_dataset_field WHERE dataset_uuid = %(d)s",
            d=dataset["dataset_uuid"],
        )
    }
    assert kept["table_title"] == ("主题表", False)
    assert kept["table_name"] == ("表名", True)


@pytest.mark.case("DST-P04")
def test_dst_p04(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    boss = lab.person("甲报表管理员", MANAGER)
    dataset = lab.dataset(boss, "表更新", "private")
    one = lab.chart(dataset, "明细")
    board = lab.board(boss, "用到它的", [one, {**one, "title": "明细二"}])
    page = ui(boss, f"/datasets/{dataset['dataset_uuid']}")
    watch(page, "返回 409", "返回 404")

    def remove() -> Locator:
        page.get_by_role("button", name="更多操作").first.click()
        menu_item(page, "删除").click()
        return confirm(page, "删除")

    remove()
    said = page.locator(".ant-message-notice").last
    expect(said).to_be_visible()
    print("有图在用时：", said.inner_text())
    screens.take(page, "有图在用")
    assert "2" in said.inner_text()
    expect(page.get_by_role("tab", name="使用情况")).to_have_attribute("aria-selected", "true")
    expect(page.locator(".ant-tabs-tabpane-active tbody tr.ant-table-row")).to_have_count(2)
    path = f"/report/v1/datasets/{dataset['dataset_uuid']}"
    assert lab.api(boss).refusal("DELETE", path) == (409, "DATASET_IN_USE")
    lab.api(boss).delete(f"/report/v1/dashboards/{board['dashboard_uuid']}")
    page.reload()
    quiet(page)
    page.get_by_role("button", name="更多操作").first.click()
    menu_item(page, "删除").click()
    ask = page.locator(".ant-modal-confirm").last
    expect(ask).to_contain_text("删除后无法恢复，相关授权一并删除")
    button(ask, "删除").click()
    toast(page, "已删除")
    page.wait_for_url(re.compile(r"/datasets$"))
    search(page, "搜索名称、描述、表名", dataset["name"])
    expect(page.locator("tbody tr.ant-table-row")).to_have_count(0)
    gone = "SELECT id FROM rp_dataset WHERE dataset_uuid = %(d)s"
    assert lab.rows(gone, d=dataset["dataset_uuid"]) == []
    assert lab.objects(dataset["dataset_uuid"]) == []


@pytest.mark.case("MET-P01")
def test_met_p01(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    boss = lab.person("甲报表管理员", MANAGER)
    usage, small = lab.dataset(boss, "用量", table=USAGE), lab.dataset(boss, "表更新")
    board = lab.board(boss, "要用它的", [lab.chart(small, "明细")])
    page = ui(boss, f"/datasets/{usage['dataset_uuid']}")
    watch(page)

    def write(text: str) -> Locator:
        page.get_by_role("textbox", name="表达式").fill(text)
        dialog(page, "新建指标").locator(".ant-modal-title").click()
        page.wait_for_timeout(900)
        return dialog(page, "新建指标")

    def fresh() -> None:
        page.get_by_role("tab", name="指标").click()
        button(page, "新建指标").click()
        expect(dialog(page, "新建指标")).to_be_visible()

    fresh()
    box = write("[费用] / [调用次数]")
    expect(box.locator(".rp-warn-text").first).to_contain_text("聚合函数")
    expect(button(box, "保存")).to_be_disabled()
    screens.take(page, "没有聚合函数")
    marked = box.locator(".rp-expr-box pre span[class*='bad'], .rp-expr-box pre span[class*='err']")
    marks = marked.count()
    box = write("AVG([费用] / [调用次数])")
    expect(box.locator(".rp-warn-text").first).to_contain_text("逐行")
    print("AVG 里做除法：", box.locator(".rp-warn-text").first.inner_text())
    screens.take(page, "先逐行再平均")
    page.goto(page.url.replace(usage["dataset_uuid"], small["dataset_uuid"]))
    quiet(page)
    fresh()
    box = write("COUNT(*) / COUNT(DISTINCT [表名])")
    expect(box.locator(".rp-ok")).to_contain_text("整体 1", timeout=20_000)
    print("按表试算：", box.inner_text()[-260:].replace("\n", " / "))
    screens.take(page, "试算")
    name = lab.named("每张表的行数")
    box.get_by_placeholder("例如：毛利率").fill(name)
    box.get_by_text("小数", exact=True).first.click()
    button(box, "保存").click()
    toast(page, "已保存")
    expect(row(page, name)).to_have_count(1)
    kept = "SELECT data_type FROM rp_dataset_metric WHERE dataset_uuid = %(d)s AND name = %(n)s"
    assert lab.rows(kept, d=small["dataset_uuid"], n=name) == [{"data_type": "decimal"}]
    chart = board["charts"][0]["chart_uuid"]
    page.goto(
        f"{page.url.split('/datasets/')[0]}/editor/{board['dashboard_uuid']}/{chart}",
    )
    quiet(page)
    expect(page.locator(".rp-field-item").filter(has_text=name)).to_have_count(1)
    assert marks, "没有标出表达式哪里写错"


@pytest.mark.case("MET-P02")
def test_met_p02(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    boss = lab.person("甲报表管理员", MANAGER)
    dataset = lab.metric(boss, lab.dataset(boss, "表更新"), "要删的指标", "COUNT([表名])")
    charts = [lab.chart(dataset, "会坏的", metric="要删的指标"), lab.chart(dataset, "不变的")]
    board = lab.board(boss, "用到它的", charts)
    page = ui(boss, f"/datasets/{dataset['dataset_uuid']}")
    watch(page)
    page.get_by_role("tab", name="指标").click()
    row_action(page, row(page, "要删的指标"), "删除")
    ask = page.locator(".ant-modal-confirm").last
    expect(ask).to_contain_text("使用该指标的图表将无法显示")
    button(ask, "删除").click()
    toast(page, "已删除")
    page.goto(f"{page.url.split('/datasets/')[0]}/dashboards/{board['dashboard_uuid']}")
    quiet(page)
    expect(card(page, "会坏的").get_by_text("指标已删除")).to_be_visible()
    expect(card(page, "不变的").locator("tbody tr.ant-table-row")).to_have_count(2)
    screens.take(page, "指标删了以后的看板")
    chart = board["charts"][0]["chart_uuid"]
    page.goto(page.url.replace("/dashboards/", "/editor/") + f"/{chart}")
    quiet(page)
    screens.take(page, "指标删了以后的编辑器")
    head = page.locator(".rp-slot-h").filter(has_text=re.compile("^列"))
    pick = page.locator(".rp-slot").filter(has=head).locator(".ant-select").first
    choose(page, pick, COUNT)
    page.wait_for_timeout(800)
    button(page, "保存").click()
    toast(page, "已保存到")
    page.wait_for_url(re.compile("/edit$"))
    page.goto(page.url.removesuffix("/edit"))
    expect(card(page, "会坏的").locator("tbody tr.ant-table-row")).to_have_count(2)
    gone = "SELECT id FROM rp_dataset_metric WHERE dataset_uuid = %(d)s AND name = '要删的指标'"
    assert lab.rows(gone, d=dataset["dataset_uuid"]) == []
