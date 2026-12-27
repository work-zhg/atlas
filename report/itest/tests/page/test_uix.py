from __future__ import annotations

import copy
from collections.abc import Callable
from typing import Any

import pytest
from atlas_itest.api import Api
from atlas_itest.browser import Screens, button
from atlas_itest.company import add_person
from atlas_itest.walk import Walk, quiet
from conftest import MANAGER, UI, USAGE, Lab
from playwright.sync_api import Page, expect

Ui = Callable[[str, str], Page]
OTHER_ADMIN = "乙管理员"


@pytest.mark.case("UIX-P01")
def test_uix_p01(lab: Lab, ui: Ui, screens: Screens) -> None:
    boss = lab.person("甲报表管理员", MANAGER)
    dataset = lab.dataset(boss, "表更新")
    lab.dataset(boss, "用量", table=USAGE)
    kinds = ("Table", "Kpi", "Line", "Column", "Bar", "Pie")
    dims = {"Kpi": (), "Line": ("biz_date",)}
    charts = [
        lab.chart(dataset, f"图{at}{kind}", kind, dims.get(kind, ("table_title",)))
        for at, kind in enumerate(kinds)
    ]
    board = lab.board(boss, "走查看板", charts, publish=False)
    home = f"/dashboards/{board['dashboard_uuid']}"
    first = board["charts"][0]["chart_uuid"]
    pages = {
        "看板列表": "/dashboards",
        "看板": home,
        "看板编辑": f"{home}/edit",
        "图表编辑": f"/editor/{board['dashboard_uuid']}/{first}",
        "新建图表": f"/editor/{board['dashboard_uuid']}/new",
        "数据集列表": "/datasets",
        "数据集": f"/datasets/{dataset['dataset_uuid']}",
        "数据源": "/connections",
    }
    page = ui(boss, "/dashboards")
    walk = Walk(page, screens, f"{lab.config.base_url}{UI}")
    walk.all(pages)
    for where, path in pages.items():
        page.goto(f"{walk.url}{path}")
        page.reload()
        quiet(page)
        if not page.url.endswith(path):
            walk.note(where, f"刷新以后到了 {page.url}")
    page.set_viewport_size({"width": 1280, "height": 800})
    walk.all({f"{where}-1280": path for where, path in pages.items()}, deep=False)
    page.goto(f"{walk.url}{home}")
    quiet(page)
    page.wait_for_timeout(2000)
    page.emulate_media(media="print")
    screens.take(page, "打印")
    assert page.locator(".rp-card").count() == len(kinds)
    assert page.locator(".rp-card canvas, .rp-card table, .rp-kpi").count() >= len(kinds)
    cut = page.locator(".rp-card").evaluate_all(
        "els => els.filter(e => getComputedStyle(e).breakInside !== 'avoid').length"
    )
    assert cut == 0
    paper = page.pdf(format="A4", print_background=True)
    (lab.config.report_dir / "report-UIX-P01-打印.pdf").write_bytes(paper)
    page.emulate_media(media="screen")
    assert walk.wrong == [], "\n".join(walk.wrong)


@pytest.mark.case("UIX-P02")
def test_uix_p02(
    lab: Lab,
    ui: Ui,
    companies: Any,
    api_as: Callable[..., Api],
    page_as: Callable[..., Page],
    screens: Screens,
) -> None:
    peer = lab.person("甲同事")
    page = ui(peer, "/connections")
    quiet(page)
    screens.take(page, "没有角色的人打开数据源")
    expect(page.get_by_text("报表管理员")).to_be_visible()
    other = copy.deepcopy(companies["yi"])
    other.path = f"{lab.company.path}.yi"
    boss = lab.named("乙报表管理员")
    add_person(lab.config, other, api_as(other, OTHER_ADMIN), boss, lab.account(), MANAGER)
    empty = page_as(other, boss, f"{UI}/dashboards")
    wrong = []
    for path, name, make in (
        ("/dashboards", "看板", "新建看板"),
        ("/datasets", "数据集", "新建数据集"),
        ("/connections", "数据源", "新建数据源"),
    ):
        empty.goto(f"{lab.config.base_url}{UI}{path}")
        quiet(empty)
        screens.take(empty, f"乙管理员看{name}")
        found = button(empty, make)
        if not found.count():
            wrong.append(f"{name}没有「{make}」")
        said = empty.locator("body").inner_text()[-200:].replace("\n", " / ")
        print(f"{name}：{said}")
    assert wrong == []
