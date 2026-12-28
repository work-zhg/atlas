from __future__ import annotations

import re
from collections.abc import Callable

import pytest
from atlas_itest.browser import PageProblems, Screens, button, dialog, toast
from atlas_itest.kit import until
from conftest import (
    API,
    ATLAS,
    DEV,
    LEAD,
    PM,
    VIEWER,
    Lab,
    answers,
    decide,
    goto,
    hand_in,
)
from playwright.sync_api import Locator, Page, expect

Ui = Callable[[str, str], Page]
Watch = Callable[..., PageProblems]


def switcher(page: Page) -> Locator:
    return page.locator('header button[class*="shell_team"]').first


def member(page: Page, name: str) -> Locator:
    return page.locator("tbody tr.ant-table-row").filter(has_text=name)


def level(page: Page, name: str, label: str) -> None:
    member(page, name).locator(".ant-select").click()
    popup = page.locator(".ant-select-dropdown:not(.ant-select-dropdown-hidden)").last
    popup.locator(".ant-select-item-option").filter(has_text=label).first.click()
    expect(member(page, name)).to_contain_text(label)


def add(page: Page, name: str, label: str) -> None:
    button(page, "添加成员").click()
    box = dialog(page, "添加成员 ·")
    box.locator(".ant-select").first.click()
    page.keyboard.type(name)
    popup = page.locator(".ant-select-dropdown:not(.ant-select-dropdown-hidden)").last
    popup.locator(".ant-select-item-option").filter(has_text=name).first.click()
    box.locator(".ant-modal-title").click()
    box.locator(".ant-select").last.click()
    popup = page.locator(".ant-select-dropdown:not(.ant-select-dropdown-hidden)").last
    popup.locator(".ant-select-item-option").filter(has_text=label).first.click()
    button(box, "添加").click()
    expect(member(page, name)).to_contain_text(label)


@pytest.mark.case("TEM-P01")
def test_tem_p01(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    page = ui(LEAD, "/projects")
    watch(page, "/teams 返回 4", "/members")
    name = lab.named("新团队")
    for turn in range(2):
        switcher(page).click()
        page.get_by_role("menuitem", name="新建团队").click()
        box = dialog(page, "新建团队")
        box.get_by_placeholder("如：研发二部").fill(name)
        button(box, "创建").click()
        if turn == 0:
            page.wait_for_url(re.compile(r"/team$"))
            expect(switcher(page)).to_contain_text(name)
            expect(member(page, LEAD)).to_contain_text("团队管理员")
        else:
            toast(page, re.compile("已存在"))
            screens.take(page, "同名的建不了")
            button(box, "取消").click()
    add(page, PM, "读写")
    add(page, VIEWER, "只读")
    screens.take(page, "加了两个人")
    team = lab.rows("SELECT * FROM tf_team WHERE name = %(n)s", n=name)
    assert len(team) == 1
    assert (team[0]["status"], str(team[0]["created_by"])) == ("active", lab[LEAD].id)
    each = str(team[0]["uuid"])

    def teams_of(who: str) -> list[dict]:
        found = lab.api(who).get(f"{API}/teams", q=name)["data"]
        return [t for t in found if t["id"] == each]

    for label, code in (("读写", "WRITE"), ("只读", "READ")):
        level(page, VIEWER, label)
        waited = until(lambda want=code: [t["my_level"] for t in teams_of(VIEWER)] == [want], 30, 1)
        print(f"改成{label}以后 {waited:.0f} 秒生效")
    button_of = member(page, LEAD).get_by_role("button")
    button_of.last.click()
    menu = page.locator(".ant-dropdown:not(.ant-dropdown-hidden)").last
    if menu.count():
        menu.get_by_role("menuitem", name="移出团队").click()
    button(page.locator(".ant-modal-confirm").last, "移出").click()
    toast(page, re.compile("至少保留一"))
    screens.take(page, "移不出最后一个管理员")
    levels = {
        str(r["user_uuid"]): r["level"]
        for r in lab.rows(
            "SELECT a.user_uuid, a.level FROM uc_data_acl a"
            " JOIN uc_data_object o ON o.uuid = a.data_object_uuid"
            " WHERE o.data_id = %(t)s AND a.user_uuid IS NOT NULL",
            "atlas_usercenter",
            t=each,
        )
    }
    assert levels[lab[VIEWER].id] == 1
    assert [k for k, v in levels.items() if v == 3] == [lab[LEAD].id]
    button(page, "添加成员").click()
    box = dialog(page, "添加成员 ·")
    expect(box.get_by_text(re.compile("部门"))).to_be_visible(timeout=3_000)


@pytest.mark.case("TEM-P02")
def test_tem_p02(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    one = lab.worker("产品助手")
    status, _ = lab.api(PM).refusal("GET", f"{ATLAS}/agents/{one.id}")
    assert status in (403, 404)
    team = lab.team()
    template, project = lab.template(team), lab.project(team)
    page = ui(LEAD, f"/projects/{project}")
    watch(page)
    expect(switcher(page)).to_contain_text(lab.named("研发一部"))
    goto(lab, page, "/team")
    expect(page.get_by_role("heading", level=1)).to_contain_text(lab.named("研发一部"))
    button(page, "接入数字员工").click()
    box = dialog(page, "接入数字员工 ·")
    line = box.locator(".pickrow").filter(has_text=one.name)
    expect(line).to_be_visible()
    screens.take(page, "可接入的")
    button(line, "接入").click()
    toast(page, "已接入")
    expect(line).to_contain_text("已接入")
    expect(button(line, "接入")).to_have_count(0)
    button(box, "完成").click()
    expect(page.get_by_text(one.name)).to_be_visible()
    screens.take(page, "列表里有它")
    kept = lab.rows("SELECT * FROM tf_team_agent WHERE atlas_agent_id = %(a)s", a=one.id)
    assert len(kept) == 1
    assert (kept[0]["available"], str(kept[0]["added_by"])) == (True, lab[LEAD].id)

    agent = str(kept[0]["uuid"])
    lab.bind(project, template, pm=([PM], agent), dev=([DEV], agent))
    body = {"template_id": template, "title": lab.named("试用"), "form": {}}
    flow = lab.api(PM).post(f"{API}/projects/{project}/processes", body)["id"]
    lab.begin(flow)
    lab.worked(flow, "n1")
    mine = ui(PM, f"/flows/{flow}/n/n1")
    watch(mine)
    mine.get_by_placeholder(re.compile("下指令")).fill("不要用工具，只回复「在的」")
    mine.get_by_role("button", name="发送", exact=True).click()
    expect(answers(mine).last).to_contain_text("在的", timeout=180_000)
    screens.take(mine, "不用单独授权就能对话")

    name = lab.named("改过名的助手")
    found = lab.api(LEAD).get(f"{ATLAS}/agents/{one.id}")
    body = {"name": name, "description": found.get("description") or ""}
    lab.api(LEAD).patch(f"{ATLAS}/agents/{one.id}", body)

    def renamed() -> bool:
        page.reload()
        page.wait_for_timeout(2000)
        return page.get_by_text(name).count() > 0

    print(f"改名以后 {until(renamed, 90, 5):.0f} 秒跟着变")


@pytest.mark.case("TEM-P03")
def test_tem_p03(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    made = lab.setup()
    flow = lab.start(made, "归档前发起的")
    lab.begin(flow)
    lab.worked(flow, "n1")
    boss = ui(LEAD, f"/projects/{made.project}")
    watch(boss, "/processes 返回 4")
    expect(switcher(boss)).to_contain_text(lab.named("研发一部"))
    goto(lab, boss, "/team/settings")
    expect(boss.get_by_role("heading", level=1)).to_contain_text(lab.named("研发一部"))
    button(boss, "归档").click()
    button(boss.locator(".ant-modal-confirm").last, "归档").click()
    until(
        lambda: (
            lab.rows("SELECT status FROM tf_team WHERE uuid = %(t)s", t=made.team)[0]["status"]
            == "archived"
        ),
        15,
        1,
    )
    boss.wait_for_timeout(1500)
    screens.take(boss, "归档以后")
    page = ui(PM, f"/projects/{made.project}")
    watch(page, "/processes 返回 4")
    start = button(page, "发起流程")
    page.wait_for_timeout(2000)
    if start.count():
        start.first.click()
        box = dialog(page, "发起流程 ·")
        box.get_by_placeholder("一句话说清要做什么").fill(lab.named("归档以后"))
        button(box, "发起").click()
        toast(page, re.compile("归档"))
    else:
        expect(page.get_by_text(re.compile("归档")).first).to_be_visible()
    screens.take(page, "发起不了")
    goto(lab, page, f"/flows/{flow}/n/n1")
    hand_in(page)
    review = ui(DEV, f"/flows/{flow}/n/n1")
    watch(review)
    decide(review, "同意")
    goto(lab, review, f"/flows/{flow}/n/n2")
    decide(review, "同意，开始这一步")
    lab.worked(flow, "n2")
    hand_in(review)
    goto(lab, page, f"/flows/{flow}/n/n2")
    decide(page, "同意")
    until(lambda: lab.process(flow)["status"] == "completed", 30, 1)
    kept = lab.rows(
        "SELECT uuid::text AS id, status FROM tf_process WHERE project_uuid = %(p)s",
        p=made.project,
    )
    assert [(k["id"], k["status"]) for k in kept] == [(flow, "completed")]
