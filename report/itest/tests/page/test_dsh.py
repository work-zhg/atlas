from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from atlas_itest.browser import (
    PageProblems,
    Screens,
    button,
    choose,
    dialog,
    field,
    menu_item,
    row,
    search,
    toast,
)
from atlas_itest.walk import quiet
from conftest import API, COUNT, MANAGER, USAGE, Lab, card, uncover
from openpyxl import load_workbook
from playwright.sync_api import Page, expect

Ui = Callable[[str, str], Page]
Watch = Callable[..., PageProblems]
TITLE = "表中文名"
NO_ACCESS = "无查看权限"


def slot(page: Page, label: str) -> Any:
    head = page.locator(".rp-slot-h").filter(has_text=re.compile(f"^{label}"))
    return page.locator(".rp-slot").filter(has=head).locator(".ant-select").first


def draw(page: Page, title: str, kind: str, dataset: str, **slots: str) -> dict[str, Any]:
    button(page, "添加图表").click()
    page.wait_for_url(re.compile(r"/editor/.+/new"))
    source = page.locator("section").first.locator(".ant-select").first
    choose(page, source, dataset, dataset)
    page.locator(".rp-type").filter(has_text=kind).click()
    with page.expect_response(lambda r: r.url.endswith("/report/v1/query")) as got:
        for label, value in slots.items():
            choose(page, slot(page, label), value)
    page.wait_for_timeout(800)
    page.locator(".rp-props").first.get_by_placeholder("自动").fill(title)
    button(page, "保存").click()
    toast(page, "已保存到")
    page.wait_for_url(re.compile(r"/dashboards/.+/edit"))
    return got.value.json()


def pick_time(page: Page, chip: str, preset: str) -> None:
    page.locator(".rp-chip").filter(has_text=chip).click()
    button(page.locator(".ant-popover:visible").last, preset).click()


def close(page: Page) -> None:
    page.locator(".rp-page").first.click(position={"x": 4, "y": 4})
    expect(page.locator(".ant-popover:visible")).to_have_count(0)


def time_filter(**props: Any) -> dict[str, Any]:
    return {
        "kind": "time",
        "title": "日期",
        "field_code": None,
        "props": {"grain": "day", "default": "all", **props},
        "links": {},
    }


def title_filter() -> dict[str, Any]:
    return {
        "kind": "dimension",
        "title": TITLE,
        "field_code": "table_title",
        "props": {"mode": "multi", "allow_all": True, "default": []},
        "links": {},
    }


@pytest.mark.case("DSH-P01")
def test_dsh_p01(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    boss, maker = lab.person("甲报表管理员", MANAGER), lab.person("甲分析员")
    dataset = lab.dataset(boss, "表更新")
    preview = lab.api(boss).post(f"{API}/query/preview", {"dataset": dataset["dataset_uuid"]})
    total = len(preview["rows"])
    page = ui(maker, "/dashboards")
    watch(page)
    button(page, "新建看板").click()
    box = dialog(page, "新建看板")
    name = lab.named("我的看板")
    field(box, "名称").fill(name)
    box.locator(".ant-form-item").filter(has_text="分组").locator("input").fill("测试分组")
    button(box, "创建").click()
    page.wait_for_url(re.compile(r"/dashboards/.+/edit"))
    kpi = draw(page, "总数", "指标卡", dataset["name"], 数值=COUNT)
    assert kpi["result"]["rows"] == [[total]]
    line = draw(page, "按日", "折线图", dataset["name"], 横轴="数据日期", 纵轴=COUNT)
    assert sum(r[1] for r in line["result"]["rows"]) == total
    bar = draw(page, "按表", "条形图", dataset["name"], 分类=TITLE, 数值=COUNT)
    assert sorted(r[0] for r in bar["result"]["rows"]) == sorted(r[1] for r in preview["rows"])
    expect(card(page, "总数").locator(".rp-kpi .v")).to_have_text(str(total))
    last = card(page, "按表")
    covered = uncover(page, "按表")
    last.locator(".rp-drag").drag_to(card(page, "总数"))
    corner = last.locator(".rp-resize").bounding_box()
    assert corner
    page.mouse.move(corner["x"] + 4, corner["y"] + 4)
    page.mouse.down()
    page.mouse.move(corner["x"] + 320, corner["y"] + 40, steps=8)
    page.mouse.up()
    button(page, "添加筛选器").click()
    menu_item(page, "时间（按日）").click()
    page.wait_for_timeout(500)
    screens.take(page, "排好版")
    order = page.locator(".rp-card-title").all_inner_texts()
    spans = page.locator(".rp-card").evaluate_all("els => els.map(e => e.style.gridColumn)")
    button(page, "保存").click()
    page.wait_for_url(re.compile(r"/dashboards/[0-9a-f-]+$"))
    quiet(page)
    expect(page.locator(".rp-pill").filter(has_text="草稿").last).to_be_visible()
    assert page.locator(".rp-card-title").all_inner_texts() == order
    assert order[0] == "按表"
    shown = page.locator(".rp-card").evaluate_all("els => els.map(e => e.style.gridColumn)")
    assert shown == spans
    assert spans[0] != "span 6"
    screens.take(page, "保存以后")
    board = page.url.rsplit("/", 1)[1]
    other = ui(boss, "/dashboards")
    search(other, "搜索名称、描述", name)
    expect(other.get_by_text("没有符合条件的看板")).to_be_visible()
    page.get_by_role("button", name="更多操作").click()
    menu_item(page, "发布").click()
    toast(page, "已发布")
    (kept,) = lab.rows("SELECT * FROM rp_dashboard WHERE dashboard_uuid = %(b)s", b=board)
    assert (kept["status"], str(kept["owner_uid"])) == ("published", lab[maker].id)
    other.reload()
    search(other, "搜索名称、描述", name)
    expect(row(other, name)).to_have_count(1)
    page.get_by_role("button", name="更多操作").click()
    menu_item(page, "撤回为草稿").click()
    toast(page, "已撤回为草稿")
    other.reload()
    search(other, "搜索名称、描述", name)
    expect(other.get_by_text("没有符合条件的看板")).to_be_visible()
    (kept,) = lab.rows("SELECT * FROM rp_dashboard WHERE dashboard_uuid = %(b)s", b=board)
    assert kept["status"] == "draft"
    assert len(lab.rows("SELECT id FROM rp_chart WHERE dashboard_uuid = %(b)s", b=board)) == 3
    filters = lab.rows("SELECT kind FROM rp_filter WHERE dashboard_uuid = %(b)s", b=board)
    assert [f["kind"] for f in filters] == ["time"]
    assert covered == [], "图表上点不到的地方"


@pytest.mark.case("DSH-P02")
def test_dsh_p02(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    boss, maker = lab.person("甲报表管理员", MANAGER), lab.person("甲分析员")
    small, usage = lab.dataset(boss, "表更新"), lab.dataset(boss, "用量", table=USAGE)
    preview = lab.api(boss).post(f"{API}/query/preview", {"dataset": small["dataset_uuid"]})
    names = [r[1] for r in preview["rows"]]
    charts = [
        lab.chart(small, "总数", "Kpi", ()),
        lab.chart(small, "明细"),
        lab.chart(usage, "用量", "Kpi", ()),
    ]
    board = lab.board(maker, "带筛选", charts, [time_filter(), title_filter()])
    page = ui(maker, f"/dashboards/{board['dashboard_uuid']}")
    watch(page)
    total = card(page, "总数").locator(".rp-kpi .v")
    expect(total).to_have_text(str(len(names)))
    pick_time(page, "日期", "近 7 天")
    expect(total).to_have_text(str(len(names)))
    expect(page.locator(".rp-chip").first).to_contain_text("近 7 天")
    skipped = card(page, "用量").locator("[aria-label='有筛选未应用']")
    page.locator(".rp-chip").filter(has_text=TITLE).click()
    panel = page.locator(".ant-popover:visible").last
    panel.get_by_role("checkbox", name=names[0]).check()
    expect(total).to_have_text("1")
    expect(row(card(page, "明细"), names[0])).to_have_count(1)
    expect(row(card(page, "明细"), names[1])).to_have_count(0)
    expect(skipped).to_be_visible()
    screens.take(page, "选了一张表")
    skipped.hover()
    expect(page.get_by_text("未应用以下筛选")).to_be_visible()
    tip = page.locator(".ant-tooltip:visible").last.inner_text()
    print("提示：", tip.replace("\n", " / "))
    assert TITLE in tip
    page.mouse.move(5, 5)
    close(page)
    page.locator(".rp-chip").filter(has_text=TITLE).click()
    page.wait_for_timeout(500)
    button(page.locator(".ant-popover:visible").last, "清空").click()
    expect(total).to_have_text(str(len(names)))
    close(page)
    page.locator(".rp-chip").filter(has_text="日期").first.click()
    page.wait_for_timeout(500)
    panel = page.locator(".ant-popover:visible").last
    ends = panel.locator(".ant-picker-input input")
    ends.nth(0).click()
    ends.nth(0).fill("2020-01-01")
    page.keyboard.press("Enter")
    ends.nth(1).fill("2020-01-07")
    page.keyboard.press("Enter")
    button(panel, "确定").click()
    expect(card(page, "明细").get_by_text("暂无数据").first).to_be_visible()
    screens.take(page, "没有数据的日期")
    expect(page.get_by_text("加载失败")).to_have_count(0)


@pytest.mark.case("DSH-P03")
def test_dsh_p03(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    boss, maker = lab.person("甲报表管理员", MANAGER), lab.person("甲分析员")
    dataset = lab.dataset(boss, "表更新")
    board = lab.board(maker, "两人改", [lab.chart(dataset, "明细")])
    path = f"/dashboards/{board['dashboard_uuid']}/edit"
    first, second = ui(maker, path), ui(boss, path)
    watch(second, "返回 409")
    renamed = lab.named("甲改的标题")
    expect(card(second, "明细").locator("tbody tr.ant-table-row").first).to_be_visible()
    first.locator(".rp-title-input").fill(renamed)
    button(first, "保存").click()
    toast(first, "已保存")

    def widen(page: Page) -> None:
        card(page, "明细").locator(".rp-card-body").click(position={"x": 30, "y": 200}, force=True)
        width = page.locator("aside").last.locator(".ant-input-number-input").first
        width.fill("12")
        width.press("Tab")

    widen(second)
    button(second, "保存").click()
    toast(second, "看板已被其他人修改，请刷新后重试")
    screens.take(second, "被别人改过")
    second.get_by_role("button", name="退出编辑").click()
    ask = second.locator(".ant-modal-confirm").last
    expect(ask).to_contain_text("放弃未保存的修改")
    button(ask, "放弃").click()
    second.wait_for_url(re.compile(r"/dashboards/[0-9a-f-]+$"))
    button(second, "编辑").click()
    second.wait_for_url(re.compile("/edit$"))
    expect(card(second, "明细").locator("tbody tr.ant-table-row").first).to_be_visible()
    second.wait_for_timeout(1500)
    shown = second.locator(".rp-title-input").input_value()
    screens.take(second, "重新打开编辑页")
    widen(second)
    button(second, "保存").click()
    said = second.locator(".ant-message-notice").filter(has_text=re.compile("已保存|修改")).last
    expect(said).to_be_visible()
    kept = lab.read(boss, board["dashboard_uuid"])
    print("再打开时标题：", shown, "；保存时说：", said.inner_text(), "；最后：", kept["name"])
    assert shown == renamed, "重新打开编辑页还是旧标题"
    assert (kept["name"], kept["charts"][0]["width"]) == (renamed, 12)


@pytest.mark.case("DSH-P04")
def test_dsh_p04(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    boss, maker, peer = (
        lab.person("甲报表管理员", MANAGER),
        lab.person("甲分析员"),
        lab.person("甲同事"),
    )
    dataset = lab.dataset(boss, "表更新")
    charts = [lab.chart(dataset, "总数", "Kpi", ()), lab.chart(dataset, "明细")]
    board = lab.board(maker, "原来的", charts, [time_filter(), title_filter()])
    before = lab.read(maker, board["dashboard_uuid"])
    page = ui(peer, f"/dashboards/{board['dashboard_uuid']}")
    watch(page)
    expect(button(page, "复制到我的看板")).to_be_visible()
    expect(button(page, "编辑")).to_have_count(0)
    expect(page.get_by_role("button", name="更多操作")).to_have_count(0)
    screens.take(page, "别人的看板")
    button(page, "复制到我的看板").click()
    toast(page, "已复制")
    page.wait_for_url(re.compile("/edit$"))
    copied = page.url.split("/")[-2]
    title = page.locator(".rp-title-input")
    expect(title).to_have_value(re.compile("（副本）$"))
    title.fill(lab.named("我的副本"))
    covered = uncover(page, "总数")
    card(page, "总数").locator(".rp-card-acts button").last.click()
    expect(card(page, "总数")).to_have_count(0)
    button(page, "保存").click()
    toast(page, "已保存")
    page.wait_for_url(re.compile(r"/dashboards/[0-9a-f-]+$"))
    lines = card(page, "明细").locator("tbody tr.ant-table-row")
    expect(lines).to_have_count(2)
    page.wait_for_timeout(2000)
    page.locator(".rp-chip").filter(has_text=TITLE).click()
    page.wait_for_timeout(500)
    page.locator(".ant-popover:visible").last.get_by_role("checkbox").first.click()
    expect(lines).to_have_count(1)
    screens.take(page, "副本里用筛选")
    after = lab.read(maker, board["dashboard_uuid"])
    assert after == before | {"starred": after["starred"]}
    (kept,) = lab.rows("SELECT * FROM rp_dashboard WHERE dashboard_uuid = %(b)s", b=copied)
    assert (kept["status"], str(kept["owner_uid"])) == ("draft", lab[peer].id)
    assert str(kept["copied_from"]) == board["dashboard_uuid"]
    assert covered == [], "图表上点不到的地方"


@pytest.mark.case("DSH-P05")
def test_dsh_p05(lab: Lab, ui: Ui, watch: Watch, screens: Screens, tmp_path: Path) -> None:
    boss, peer = lab.person("甲报表管理员", MANAGER), lab.person("甲同事")
    public, private = lab.dataset(boss, "表更新"), lab.dataset(boss, "订单", "private")
    preview = lab.api(boss).post(f"{API}/query/preview", {"dataset": public["dataset_uuid"]})
    charts = [
        lab.chart(public, "明细"),
        lab.chart(public, "按表名", dims=("table_name",)),
        lab.chart(private, "订单"),
    ]
    board = lab.board(boss, "要导出的", charts, [time_filter()])
    page = ui(peer, f"/dashboards/{board['dashboard_uuid']}")
    watch(page)
    expect(card(page, "明细").locator("tbody tr.ant-table-row")).to_have_count(2)
    expect(card(page, "订单").get_by_text(NO_ACCESS)).to_be_visible()
    pick_time(page, "日期", "近 7 天")
    expect(card(page, "明细").locator("tbody tr.ant-table-row")).to_have_count(2)
    on_page = [
        [c.strip() for c in line.split("\t")]
        for line in card(page, "明细").locator("tbody tr.ant-table-row").all_inner_texts()
    ]
    button(page, "导出").click()
    with page.expect_download() as got:
        menu_item(page, "导出 Excel").click()
    assert got.value.suggested_filename == f"{board['name']}.xlsx"
    file = tmp_path / "out.xlsx"
    got.value.save_as(file)
    screens.take(page, "导出以后")
    sheets = load_workbook(file, read_only=True).worksheets
    assert [s.title for s in sheets] == ["明细", "按表名", "订单"]
    first, second, third = ([list(r) for r in s.iter_rows(values_only=True)] for s in sheets)
    assert first[0] == [TITLE, COUNT]
    assert [[str(c) for c in line] for line in first[1:]] == on_page
    assert sorted(line[0] for line in second[1:]) == sorted(r[0] for r in preview["rows"])
    print("没权限的那一页：", third)
    assert len(third) == 1
    assert re.search("没有|无", str(third[0][0]))


@pytest.mark.case("DSH-P06")
def test_dsh_p06(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    maker, peer = lab.person("甲分析员"), lab.person("甲同事")
    groups = [lab.named(f"组{n}") for n in "一二三"]
    names = {lab.board(maker, f"看板{n:02d}号", [], group=groups[n % 3])["name"] for n in range(30)}
    page = ui(peer, "/dashboards")
    watch(page)
    search(page, "搜索名称、描述", lab.mark)
    seen: list[str] = []
    for _ in range(4):
        quiet(page)
        page.wait_for_timeout(500)
        seen += [
            t.split("\n")[0].strip()
            for t in page.locator("tbody tr.ant-table-row").all_inner_texts()
        ]
        following = page.locator(".ant-pagination-next:not(.ant-pagination-disabled)")
        if not following.count():
            break
        following.click()
    screens.take(page, "最后一页")
    assert sorted(n.split("\t")[0] for n in seen) == sorted(names)
    page.reload()
    quiet(page)
    search(page, "搜索名称、描述", lab.mark)
    picked = [lab.named("看板03号"), lab.named("看板07号")]
    for name in picked:
        search(page, "搜索名称、描述", name)
        row(page, name).get_by_role("button", name="收藏").click()
        expect(row(page, name).get_by_role("button", name="取消收藏")).to_be_visible()
    search(page, "搜索名称、描述", "")
    page.locator(".ant-segmented-item").filter(has_text="收藏").click()
    quiet(page)
    expect(page.locator("tbody tr.ant-table-row")).to_have_count(2)
    for name in picked:
        expect(row(page, name)).to_have_count(1)
    screens.take(page, "收藏")
    page.locator(".ant-segmented-item").filter(has_text="全部").click()
    group = page.locator(".ant-select").filter(has_text="全部分组")
    choose(page, group, groups[1], groups[1])
    search(page, "搜索名称、描述", "号")
    expect(page.locator("tbody tr.ant-table-row")).to_have_count(10)
    other = ui(maker, "/dashboards")
    other.locator(".ant-segmented-item").filter(has_text="收藏").click()
    quiet(other)
    expect(other.locator("tbody tr.ant-table-row")).to_have_count(0)
    stars = lab.rows("SELECT uid FROM rp_dashboard_star WHERE uid = %(u)s", u=lab[peer].id)
    assert len(stars) == 2
