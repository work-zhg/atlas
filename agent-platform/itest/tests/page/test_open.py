from __future__ import annotations

import re
from collections.abc import Callable

import pytest
from atlas_itest.browser import (
    PageProblems,
    Screens,
    button,
    dialog,
    field,
    fill_sign_in,
)
from atlas_itest.company import new_password
from atlas_itest.desk import BASIC, BOSS, Desk
from atlas_itest.kit import until
from atlas_itest.walk import Walk, quiet
from conftest import ATLAS, UI
from playwright.sync_api import BrowserContext, Page, expect

Console = Callable[..., Page]
Watch = Callable[..., PageProblems]
NewContext = Callable[..., BrowserContext]
TENANT_LIST = "/opscenter-ui/tenants"
SIGNED_OUT = (r"返回 401", r"auth/(refresh|login) 返回 403")
CLOSED_OUT = "企业账号已停用或已到期"
AGENTS = "SELECT agent_uuid, name, status FROM agent WHERE tenant_uuid = %(t)s ORDER BY id"
OPS_PAGES = {
    "模型市场": "/modelgateway-ops-ui/market",
    "技能市场": "/skill-ops-ui/market",
    "沙箱模板": "/atlas-ops-ui/templates",
    "记忆作用域": "/memory-ops-ui/scopes",
}


@pytest.mark.case("ENV-P01")
def test_env_p01(
    desk: Desk, console: Console, new_context: NewContext, watch: Watch, screens: Screens
) -> None:
    page = console(TENANT_LIST)
    watch(page)
    button(page, "开通企业").click()
    box = dialog(page, "开通企业")
    code = desk.code()
    values = {
        "企业名称": f"开通就能用{desk.mark}",
        "企业代码": code,
        "姓名": BOSS,
        "账号": "admin",
        "邮箱": "admin@example.com",
    }
    for label, value in values.items():
        field(box, label).fill(value)
    box.get_by_text("应用、配额与初始化内容").click()
    apps = box.locator(".ant-form-item").filter(
        has=page.locator(".ant-form-item-label").get_by_text("应用", exact=True)
    )
    choices = apps.last.locator(".ant-checkbox-wrapper")
    expect(choices.first).to_be_visible()
    for choice in choices.all():
        if "ant-checkbox-wrapper-checked" not in (choice.get_attribute("class") or ""):
            choice.click()
    picked = choices.count()
    screens.take(page, "勾上全部应用")
    button(box, "开通").click()
    done = dialog(page, "企业已创建")
    expect(done).to_be_visible(timeout=60_000)
    line = done.locator(".ops-once-row").filter(has_text="临时密码").locator(".ops-mono")
    temp = line.inner_text().strip()
    company = desk.keep(desk.find(code), temp)
    button(done, "完成").click()
    page.wait_for_url(re.compile(f"/tenants/{company.id}"))
    print(f"勾了 {picked} 个应用，{desk.settled(company):.0f} 秒全部开通完")
    page.reload()
    quiet(page)
    screens.take(page, "开通以后的企业")
    (opened,) = desk.kinds(company, "OPEN")
    assert opened["status"] == "DONE"
    steps = desk.rows(
        "atlas_opscenter",
        "SELECT system, status, last_error FROM ops_operation_step"
        " WHERE operation_uuid = %(o)s ORDER BY seq",
        o=opened["operation_uuid"],
    )
    print("开通的每一步：", [s["system"] for s in steps])
    assert {(s["status"], s["last_error"]) for s in steps} == {("DONE", None)}, steps
    shown = desk.api.get(f"/opscenter/api/tenants/{company.id}")
    tenant = shown.get("tenant", shown)
    assert tenant["status"] == "active"

    mine = new_context().new_page()
    mine.goto(f"{desk.config.base_url}{UI}/")
    mine.wait_for_url(re.compile("/uc-ui/login"))
    watch(mine, *SIGNED_OUT)
    fill_sign_in(mine, code, "admin", temp)
    expect(mine.get_by_role("heading", name="设置新密码")).to_be_visible()
    password = new_password()
    if field(mine, "当前密码（临时密码）").count():
        field(mine, "当前密码（临时密码）").fill(temp)
    field(mine, "新密码").fill(password)
    field(mine, "确认新密码").fill(password)
    button(mine, "设置并进入").click()
    expect(mine.get_by_role("heading", name="设置新密码")).to_have_count(0, timeout=20_000)
    mine.wait_for_load_state("networkidle")
    company.people[BOSS].password = password
    print("改完密码到了", mine.url.removeprefix(desk.config.base_url))
    api = desk.boss(company)
    until(lambda: bool(api.get(f"{ATLAS}/agents")), 60, 3)
    ready = until(lambda: api.status("GET", f"{ATLAS}/agents/default") == 200, 120, 3)
    print(f"又过了 {ready:.0f} 秒有默认智能体")
    assert api.get(f"{ATLAS}/agents/default")["name"] == "通用助手"
    mine.goto(f"{desk.config.base_url}{UI}/")
    quiet(mine)
    expect(mine.get_by_label("消息输入框")).to_be_visible(timeout=30_000)
    screens.take(mine, "首页")
    mine.goto(f"{desk.config.base_url}{UI}/agents")
    quiet(mine)
    expect(mine.get_by_text("通用助手").first).to_be_visible()
    screens.take(mine, "智能体列表")
    (helper,) = [a for a in desk.rows("atlas", AGENTS, t=company.id) if a["name"] == "通用助手"]
    assert helper["status"] == "enabled"


@pytest.mark.case("END-P01")
def test_end_p01(
    desk: Desk, console: Console, page_as: Callable[..., Page], watch: Watch, screens: Screens
) -> None:
    company = desk.open("停用以后", *BASIC)
    boss = desk.boss(company)
    until(lambda: boss.status("GET", f"{ATLAS}/agents/default") == 200, 120, 3)
    before = desk.rows("atlas", AGENTS, t=company.id)
    assert before
    mine = page_as(company, BOSS, f"{UI}/agents")
    quiet(mine)
    page = console(f"{TENANT_LIST}/{company.id}")
    watch(page)
    head = page.locator("h1").first.locator("xpath=ancestor::*[.//button][1]")
    stop = button(head, "停用")
    if not stop.count():
        head.get_by_role("button", name="更多操作").click()
        stop = page.get_by_role("menuitem", name="停用")
    stop.click()
    ask = dialog(page, "停用「")
    ask.locator("input, textarea").first.fill("集成测试停用")
    button(ask, "停用").click()
    expect(page.locator("h1")).to_contain_text("已停用", timeout=60_000)
    screens.take(page, "已停用")

    def out() -> bool:
        mine.reload()
        mine.wait_for_timeout(2500)
        return "/uc-ui/login" in mine.url

    print(f"停用以后 {until(out, 330, 5):.0f} 秒，开着的页面转到登录页")
    fill_sign_in(mine, company.code, "admin", company.people[BOSS].password)
    expect(mine.locator(".ant-alert")).to_contain_text(CLOSED_OUT)
    screens.take(mine, "不能再登录")
    refused = boss.status("GET", f"{ATLAS}/agents")
    assert refused in (401, 403)
    assert desk.tenant(company)["status"] == "suspended"
    (stopped,) = desk.kinds(company, "SUSPEND")
    assert (stopped["status"], stopped["reason"]) == ("DONE", "集成测试停用")
    assert desk.rows("atlas", AGENTS, t=company.id) == before


@pytest.mark.case("UIX-P04")
def test_uix_p04(desk: Desk, console: Console, screens: Screens) -> None:
    page = console(OPS_PAGES["模型市场"])
    walk = Walk(page, screens, desk.config.base_url)
    walk.all(OPS_PAGES)
    page.set_viewport_size({"width": 1280, "height": 800})
    walk.all({f"{where}-1280": path for where, path in OPS_PAGES.items()}, deep=False)
    print("走查：", *walk.wrong, sep="\n  ")
    assert walk.wrong == []
