from __future__ import annotations

import re
from collections.abc import Callable

import pytest
from atlas_itest.browser import PageProblems, Screens, button, dialog, row_action
from atlas_itest.kit import until
from conftest import API, DEV, LEAD, PM, VIEWER, Lab, goto, hand_in, status
from playwright.sync_api import Locator, Page, expect

Ui = Callable[[str, str], Page]
Watch = Callable[..., PageProblems]


def line_of(page: Page, role: str) -> Locator:
    return page.locator("tbody tr.ant-table-row").filter(
        has=page.locator("td").first.get_by_text(role, exact=True)
    )


def cell(page: Page, role: str, column: int) -> Locator:
    return line_of(page, role).locator("td").nth(column).locator(".ant-select")


def pick(page: Page, box: Locator, name: str) -> None:
    box.click()
    popup = page.locator(".ant-select-dropdown:not(.ant-select-dropdown-hidden)").last
    popup.locator(".ant-select-item-option").filter(has_text=name).first.click()
    page.keyboard.press("Escape")


@pytest.mark.case("PRJ-P01")
def test_prj_p01(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    team = lab.team()
    one, two = lab.worker("产品助手"), lab.worker("开发助手")
    lab.hire(team, one, two)
    lab.template(team)
    first = lab.project(team, "先有的项目")
    page = ui(LEAD, f"/projects/{first}")
    watch(page)
    picker = page.locator('header button[class*="shell_team"]').first
    expect(picker).to_contain_text(lab.named("研发一部"))
    page.get_by_title("新建项目").first.click()
    box = dialog(page, "新建项目 ·")
    name = lab.named("登录改造")
    box.locator("input").first.fill(name)
    button(box, "创建").click()
    page.wait_for_url(re.compile(r"/projects/[0-9a-f-]{36}/config$"))
    project = page.url.split("/")[-2]
    button(page, "绑定流程模板").click()
    dialog(page, "绑定流程模板").locator(".radio-card").first.click()
    expect(page.get_by_text("还差 2 个角色没配齐")).to_be_visible()
    cell(page, "产品", 2).click()
    popup = page.locator(".ant-select-dropdown:not(.ant-select-dropdown-hidden)").last
    expect(popup.locator(".ant-select-item-option").filter(has_text=PM)).to_have_count(1)
    expect(popup.get_by_text(VIEWER)).to_have_count(0)
    screens.take(page, "只能选到读写以上的成员")
    popup.locator(".ant-select-item-option").filter(has_text=PM).click()
    page.keyboard.press("Escape")
    expect(line_of(page, "产品")).not_to_contain_text("缺成员")
    pick(page, cell(page, "产品", 3), one.name)
    expect(page.get_by_text("还差 1 个角色没配齐")).to_be_visible()
    screens.take(page, "还差一个角色")
    goto(lab, page, f"/projects/{project}")
    button(page, "发起流程").first.click()
    box = dialog(page, "发起流程 ·")
    card = box.locator(".radio-card.off")
    expect(card).to_contain_text(re.compile("还差：开发.*配齐才能发起"))
    expect(card.locator("input[type='radio']")).to_be_disabled()
    screens.take(page, "没配齐不能发起")
    goto(lab, page, f"/projects/{project}/config")
    pick(page, cell(page, "开发", 2), DEV)
    expect(line_of(page, "开发")).not_to_contain_text("缺成员")
    pick(page, cell(page, "开发", 3), two.name)
    expect(page.get_by_text("已配齐，可以发起")).to_be_visible()
    screens.take(page, "已配齐")
    (kept,) = lab.rows("SELECT * FROM tf_project WHERE uuid = %(p)s", p=project)
    assert kept["status"] == "active"
    roles = lab.rows(
        "SELECT r.* FROM tf_project_role r JOIN tf_project_template t"
        " ON t.uuid = r.binding_uuid WHERE t.project_uuid = %(p)s AND r.role_key = 'pm'",
        p=project,
    )
    assert sorted(r["assignee_type"] for r in roles) == ["agent", "user"]


@pytest.mark.case("PRJ-P02")
def test_prj_p02(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    made = lab.setup()
    flow = lab.start(made, "换人")
    lab.begin(flow)
    lab.worked(flow, "n1")
    boss = ui(LEAD, f"/projects/{made.project}/config")
    watch(boss, "/templates/")
    box = cell(boss, "产品", 2)
    box.locator(".ant-select-selection-item").filter(has_text=PM).locator(
        ".ant-select-selection-item-remove"
    ).click()
    until(lambda: not lab.node(flow, "n1")["executors"], 15, 1)
    expect(box).not_to_contain_text(PM)
    pick(boss, box, DEV)
    until(lambda: lab.node(flow, "n1")["executors"] == [lab[DEV].id], 15, 1)
    screens.take(boss, "产品角色换成甲开发")
    said = boss.locator(".ant-message-notice").count()
    print("换人以后有没有提示：", bool(said))

    old = ui(PM, f"/flows/{flow}/n/n1")
    watch(old)
    expect(old.locator(".stephead")).to_contain_text(DEV)
    expect(button(old.locator(".stephead"), "提交评审")).to_have_count(0)
    expect(old.get_by_text("你可以看，不能下指令")).to_be_visible()
    screens.take(old, "原来的负责人只能看")
    row_action(boss, boss.locator(".card").filter(has_text=lab.named("标准流程")).last, "解绑")
    ask = boss.locator(".ant-modal-confirm").last
    expect(ask).to_contain_text(re.compile("还有 1 条.*在跑"))
    expect(ask.get_by_role("button", name=re.compile(r"解\s*绑"))).to_be_disabled()
    screens.take(boss, "有流程在跑不能解绑")
    button(ask, "取消").click()
    new = ui(DEV, f"/flows/{flow}/n/n1")
    watch(new)
    expect(new.locator(".stephead")).to_contain_text(DEV)
    hand_in(new)
    status(new, "准出评审中")
    lab.api(LEAD).post(f"{API}/processes/{flow}/terminate", {"reason": lab.mark})
    boss.reload()
    row_action(boss, boss.locator(".card").filter(has_text=lab.named("标准流程")).last, "解绑")
    button(boss.locator(".ant-modal-confirm").last, "解绑").click()
    expect(boss.get_by_text("还没绑定流程模板")).to_be_visible()
    goto(lab, new, f"/projects/{made.project}")
    button(new, "发起流程").first.click()
    expect(dialog(new, "发起流程 ·")).to_contain_text("项目还没绑定流程模板")
    screens.take(new, "解绑以后不能用它发起")
    assert not lab.rows(
        "SELECT 1 FROM tf_project_template WHERE project_uuid = %(p)s", p=made.project
    )
    assert lab.process(flow)["status"] == "terminated"
