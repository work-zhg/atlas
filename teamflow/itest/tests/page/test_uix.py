from __future__ import annotations

import os
import re
from collections.abc import Callable

import pytest
from atlas_itest.api import Api
from atlas_itest.browser import PageProblems, Screens, button, dialog
from atlas_itest.company import Company, Person
from atlas_itest.config import Config
from atlas_itest.kit import until
from atlas_itest.walk import PHONE, Walk, quiet
from conftest import (
    API,
    DEV,
    FIRST,
    LEAD,
    OTHER_ADMIN,
    PM,
    UI,
    VIEWER,
    Lab,
    goto,
    hand_in,
    status,
)
from playwright.sync_api import Page, expect

Ui = Callable[[str, str], Page]
Watch = Callable[..., PageProblems]


@pytest.mark.case("UIX-P01")
def test_uix_p01(lab: Lab, ui: Ui, screens: Screens) -> None:
    made = lab.setup()
    running, done = lab.start(made, "进行中"), lab.start(made, "已完成")
    for flow in (running, done):
        lab.begin(flow)
        lab.worked(flow, "n1")
    lab.submit(done, "n1", PM, f"{FIRST}/需求.md")
    lab.vote(done, "n1", DEV)
    lab.vote(done, "n2", DEV)
    lab.worked(done, "n2")
    lab.submit(done, "n2", DEV, "开发方案/方案.md")
    lab.vote(done, "n2", PM)
    pages = {
        "项目": f"/projects/{made.project}",
        "项目配置": f"/projects/{made.project}/config",
        "概览": f"/flows/{running}",
        "步骤": f"/flows/{running}/n/n1",
        "文件": f"/flows/{running}/space",
        "记录": f"/flows/{running}/trace",
        "完成的概览": f"/flows/{done}",
        "完成的步骤": f"/flows/{done}/n/n2",
        "团队成员": "/team",
        "流程模板": "/team/templates",
        "模板编辑": f"/team/templates/{made.template}",
        "团队设置": "/team/settings",
        "流程市场": "/market",
    }
    page = ui(LEAD, f"/projects/{made.project}")
    wide = Walk(page, screens, f"{lab.config.base_url}{UI}").all(pages)
    page.set_viewport_size(PHONE)
    narrow = Walk(page, screens, f"{lab.config.base_url}{UI}").all(pages, deep=False)
    found = [f"电脑：{x}" for x in wide] + [f"手机：{x}" for x in narrow]
    print("\n".join(found))
    assert not found, "\n".join(found)


@pytest.mark.case("UIX-P02")
def test_uix_p02(
    config: Config,
    companies,
    api_as: Callable[[Company, str], Api],
    page_as: Callable[[Company, str, str], Page],
    lab: Lab,
    watch: Watch,
    screens: Screens,
) -> None:
    other = companies[os.environ.get("ITEST_EMPTY_COMPANY", "yi")]
    boss: Person = other.people[OTHER_ADMIN if OTHER_ADMIN in other.people else "甲管理员"]
    who = next(k for k, v in other.people.items() if v is boss)
    admin = api_as(other, who)
    had = admin.get(f"{API}/teams")["data"]
    page = page_as(other, who, f"{UI}/projects")
    watch(page)
    if not had:
        expect(page.get_by_text("你还不在任何团队里")).to_be_visible()
        expect(button(page.locator("main, body").last, "新建团队").first).to_be_visible()
        screens.take(page, "还没有团队")
        button(page, "新建团队").first.click()
    else:
        page.locator('header button[class*="shell_team"]').first.click()
        page.get_by_role("menuitem", name="新建团队").click()
    box = dialog(page, "新建团队")
    box.get_by_placeholder("如：研发二部").fill(lab.named("第一个团队"))
    button(box, "创建").click()
    page.wait_for_url(re.compile(r"/team$"))
    expect(page.get_by_text("还没接入数字员工")).to_be_visible()
    screens.take(page, "成员")
    for path, says in (
        ("/projects", "还没有项目"),
        ("/team/templates", "还没有流程模板"),
        ("/market", "流程市场"),
    ):
        page.goto(f"{config.base_url}{UI}{path}")
        expect(page.get_by_text(re.compile(says)).first).to_be_visible()
        quiet(page)
        screens.take(page, says)
    assert len(admin.get(f"{API}/teams")["data"]) == len(had) + 1
    print("一开始就没有团队：", not had)


@pytest.mark.case("UIX-P03")
def test_uix_p03(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    made = lab.setup()
    flow = lab.start(made, "只读看")
    lab.begin(flow)
    lab.worked(flow, "n1")
    page = ui(VIEWER, f"/projects/{made.project}")
    watch(page, r"/threads/\S+ 返回 404")
    expect(page.locator("tbody tr.ant-table-row").first).to_be_visible()
    hidden = ("发起流程", "提交评审", "终止流程", "上传资料", "新建项目")
    failed: list[str] = []
    for path in ("", "/n/n1", "/space", "/trace"):
        for name in hidden:
            expect(button(page, name)).to_have_count(0)
        goto(lab, page, f"/flows/{flow}{path}")
        quiet(page)
        screens.take(page, f"只读{path.replace('/', '-') or '-概览'}")
        failed += page.get_by_text(re.compile("会话不存在|连接失败")).all_inner_texts()
        for name in hidden:
            expect(button(page, name)).to_have_count(0)
        expect(page.get_by_placeholder(re.compile("下指令"))).to_have_count(0)
    for path, says in (
        ("/team/settings", "团队设置只有团队管理员能看"),
        ("/team/templates", "流程模板只有团队管理员能看"),
    ):
        goto(lab, page, path)
        expect(page.get_by_text(says)).to_be_visible()
    screens.take(page, "只有团队管理员能看")
    assert failed == []


@pytest.mark.case("UIX-P04")
def test_uix_p04(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    made = lab.setup()
    flow = lab.start(made, "两个人看")
    lab.begin(flow)
    lab.worked(flow, "n1")
    other = ui(DEV, f"/flows/{flow}")
    watch(other, "/stream", "Failed to fetch", "ERR_INTERNET_DISCONNECTED", "net::")
    first = other.locator(".fnode").first
    expect(first).to_contain_text("进行中")
    page = ui(PM, f"/flows/{flow}/n/n1")
    watch(page)
    hand_in(page)
    waited = until(lambda: "准出评审中" in first.inner_text(), 30, 0.5)
    print(f"提交以后 {waited:.1f} 秒，对方的页面变了")
    assert waited <= 15
    screens.take(other, "不用刷新就变了")
    goto(lab, other, f"/flows/{flow}/trace")
    expect(other.locator(".tline")).to_contain_text("提交评审")
    other.context.set_offline(True)
    lab.vote(flow, "n1", DEV)
    other.wait_for_timeout(60_000)
    screens.take(other, "断网时")
    other.context.set_offline(False)
    trace = other.locator(".tline")
    expect(trace).to_contain_text("同意准出", timeout=60_000)
    texts = trace.locator(".tev").all_inner_texts()
    print("记录：", texts)
    assert len(texts) == len(set(texts))
    screens.take(other, "连上以后补上了")
    goto(lab, page, f"/flows/{flow}/n/n1")
    status(page, "已准出")
