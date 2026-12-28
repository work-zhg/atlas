from __future__ import annotations

import re
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from atlas_itest.browser import (
    PageProblems,
    Screens,
    button,
    dialog,
    field,
    fill_sign_in,
    row,
    toast,
)
from atlas_itest.company import Company, new_password
from atlas_itest.walk import quiet
from conftest import OPS, UI, Desk
from playwright.sync_api import BrowserContext, Page, expect

Console = Callable[..., Page]
Watch = Callable[..., PageProblems]
CODE = "企业代码（登录时要填）"
SETTINGS = f"{OPS}/signup/settings"
SIGNED_OUT = (r"返回 401", r"auth/(refresh|login) 返回 403")


def open_signup(desk: Desk, new_context: Callable[..., BrowserContext]) -> Page:
    page = new_context().new_page()
    page.goto(f"{desk.config.base_url}/uc-ui/login")
    page.get_by_text("注册新企业").click()
    page.wait_for_url(re.compile("/uc-ui/signup"))
    return page


def sign_up(desk: Desk, page: Page, what: str) -> Company:
    code, password = desk.code(), new_password()
    values = {
        "企业名称": f"{what}{desk.mark}",
        CODE: code,
        "你的姓名": "丁注册人",
        "账号": "ding.zhu",
        "密码": password,
        "再输一次": password,
    }
    for label, value in values.items():
        field(page, label).fill(value)
    button(page, "创建企业").click()
    expect(page.get_by_role("heading", name="注册成功")).to_be_visible(timeout=60_000)
    return desk.keep(desk.find(code), password, "ding.zhu")


def restore(desk: Desk, plan: dict[str, Any]) -> None:
    now = desk.api.get(SETTINGS)
    same = ("enabled", "plan", "limits", "reserved_codes", "terms_url")
    if any(now[k] != plan[k] for k in same):
        desk.api.put(SETTINGS, {k: plan[k] for k in same} | {"version": now["version"]})


@pytest.mark.case("SGN-P01")
def test_sgn_p01(desk: Desk, new_context, console: Console, watch: Watch, screens: Screens) -> None:
    plan = desk.api.get(f"{OPS}/signup/settings")
    assert plan["enabled"]
    page = open_signup(desk, new_context)
    watch(page, *SIGNED_OUT, r"/agents/default 返回 404")
    name, code, password = f"自己注册{desk.mark}", desk.code(), new_password()
    field(page, "企业名称").fill(name)
    field(page, CODE).fill(code)
    field(page, "你的姓名").fill("丁注册人")
    expect(page.get_by_text("可以使用")).to_be_visible()
    field(page, "账号").fill("ding.zhu")
    field(page, "密码").fill("abc")
    unmet = page.locator("[aria-live='polite'] > span")
    ticked = [s.inner_text() for s in unmet.all() if s.locator("svg").count()]
    print("密码填 abc 时打勾的：", ticked, "；一共要求", unmet.all_inner_texts())
    field(page, "再输一次").fill("abc")
    button(page, "创建企业").click()
    expect(page.get_by_text("密码不符合要求")).to_be_visible()
    screens.take(page, "密码不够强")
    field(page, "密码").fill(password)
    field(page, "再输一次").fill(f"{password}x")
    expect(page.get_by_text("两次输入不一致")).to_be_visible()
    assert "/signup" in page.url
    field(page, "再输一次").fill(password)
    button(page, "创建企业").click()
    expect(page.get_by_role("heading", name="注册成功")).to_be_visible(timeout=60_000)
    company = desk.keep(desk.find(code), password, "ding.zhu")
    said = page.locator("body").inner_text()
    assert code in said
    assert "ding.zhu" in said
    screens.take(page, "注册成功")
    print("注册成功页：", said.replace("\n", " / "))
    button(page, "进入 Atlas").click()
    page.wait_for_url(re.compile("/atlas-ui"))
    unlike = []
    talk = page.get_by_label("消息输入框")
    expect(talk.or_(page.get_by_text("开始使用", exact=True)).first).to_be_visible(timeout=40_000)
    screens.take(page, "直接进了智能体平台")
    print(f"初始化又用了 {desk.settled(company):.0f} 秒")
    if not talk.count():
        page.wait_for_timeout(60_000)
        if not talk.count():
            unlike.append("默认内容早就建好了，首页还停在「还没有模型和智能体」")
            screens.take(page, "建好一分钟以后")
        page.reload()
        expect(talk).to_be_visible(timeout=40_000)
        screens.take(page, "刷新以后能对话")
    models = desk.api.get(f"{OPS}/systems/modelgateway/proxy/market/tenants/{company.id}/adoptions")
    print("开通时已经给了模型：", [m["name"] for m in models])
    page.get_by_role("button", name="我的账号").click()
    page.get_by_role("menuitem", name="退出登录").click()
    page.wait_for_url(re.compile("/login"))
    fill_sign_in(page, code, "ding.zhu", password)
    page.wait_for_url(lambda now: "/login" not in now)
    quiet(page)
    assert "/change-password" not in page.url
    admin = console(f"{UI}/signup")
    line = row(admin, code)
    expect(line).to_have_count(1)
    expect(line).to_contain_text("已完成", timeout=30_000)
    expect(line).to_contain_text(re.compile(r"\d+\.\d+\.\d+\.\d+|:"))
    screens.take(admin, "注册记录")
    now = desk.tenant(company)
    assert (now["status"], now["max_users"]) == ("active", plan["plan"]["max_users"])
    left = now["expires_at"] - datetime.now(UTC)
    assert abs(left - timedelta(days=plan["plan"]["valid_days"])) < timedelta(days=1, hours=1)
    (kept,) = desk.rows(
        "atlas_opscenter",
        "SELECT ip, length(receipt_hash) AS hashed FROM ops_signup_record WHERE tenant_uuid=%(t)s",
        t=company.id,
    )
    assert kept["ip"]
    assert kept["hashed"] == 64
    (opened,) = desk.kinds(company, "OPEN")
    assert (opened["initiator"], opened["status"]) == ("SIGNUP", "DONE")
    assert password not in str(opened["params"])
    flags = desk.rows(
        "atlas_usercenter",
        "SELECT c.must_change_password FROM uc_user_credential c JOIN uc_user u"
        " ON u.uuid = c.user_uuid WHERE u.tenant_uuid = %(t)s AND u.account = 'ding.zhu'",
        t=company.id,
    )
    assert flags == [{"must_change_password": False}]
    if models and "需要你自己准备一个模型的 API Key" in said:
        unlike.append("已经给了默认模型，注册成功页还说要自己准备 API Key")
    assert unlike == []


@pytest.mark.case("SGN-P02")
def test_sgn_p02(desk: Desk, new_context, companies, watch: Watch, screens: Screens) -> None:
    (began,) = desk.rows("atlas_opscenter", "SELECT now() AS at")
    page = open_signup(desk, new_context)
    watch(page, *SIGNED_OUT, r"/signup.* 返回 4\d\d")
    item = page.locator(".ant-form-item").filter(
        has=page.locator("label", has_text=re.compile("^企业代码"))
    )
    code = field(page, CODE)
    for typed, said in ((companies["jia"].code, "已被占用，换一个"), ("admin", "保留的，换一个")):
        code.fill(typed)
        field(page, "你的姓名").click()
        expect(item.locator(".ant-form-item-explain-error")).to_contain_text(said)
        screens.take(page, f"填{typed}")
    code.fill("Xinghe")
    expect(code).to_have_value("xinghe")
    code.fill("admin")
    password = new_password()
    values = {
        "企业名称": f"占用代码{desk.mark}",
        "你的姓名": "丁注册人",
        "账号": "ding.zhu",
        "密码": password,
        "再输一次": password,
    }
    for label, value in values.items():
        field(page, label).fill(value)
    button(page, "创建企业").click()
    page.wait_for_timeout(3000)
    expect(item.locator(".ant-form-item-explain-error")).to_contain_text("保留")
    assert "/signup" in page.url
    screens.take(page, "提交也不行")
    kept = desk.rows(
        "atlas_opscenter",
        "SELECT tenant_code FROM ops_signup_record WHERE created_at >= %(t)s"
        " AND tenant_name = %(n)s",
        t=began["at"],
        n=values["企业名称"],
    )
    assert kept == []


@pytest.mark.case("SGN-P03")
def test_sgn_p03(desk: Desk, new_context, console: Console, watch: Watch, screens: Screens) -> None:
    plan = desk.api.get(SETTINGS)
    assert plan["enabled"]
    (began,) = desk.rows("atlas_opscenter", "SELECT now() AS at")
    company = sign_up(desk, open_signup(desk, new_context), "关之前注册的")
    admin = console(f"{UI}/signup")
    watch(admin)
    switch = admin.get_by_role("switch", name="开放注册")
    try:
        switch.click()
        box = admin.locator(".ant-modal-confirm").last
        expect(box).to_contain_text("已注册的企业不受影响")
        button(box, "关闭").click()
        toast(admin, "已关闭自助注册")
        expect(switch).not_to_be_checked()
        screens.take(admin, "关掉以后")
        page = new_context().new_page()
        watch(page, *SIGNED_OUT)
        page.goto(f"{desk.config.base_url}/uc-ui/login")
        expect(button(page, "登录")).to_be_visible()
        page.wait_for_timeout(2000)
        expect(page.get_by_text("注册新企业")).to_have_count(0)
        screens.take(page, "登录页没有入口")
        page.goto(f"{desk.config.base_url}/uc-ui/signup")
        expect(page.get_by_text("暂未开放注册新企业")).to_be_visible()
        expect(page.get_by_text("请联系平台运营人员")).to_be_visible()
        expect(button(page, "创建企业")).to_have_count(0)
        screens.take(page, "直接打开注册页")
        page.goto(f"{desk.config.base_url}/uc-ui/login")
        person = company.people["丙管理员"]
        fill_sign_in(page, company.code, person.account, person.password)
        page.wait_for_url(lambda now: "/login" not in now)
        screens.take(page, "已经注册的照常登录")
        switch.click()
        button(admin.locator(".ant-modal-confirm").last, "开放").click()
        toast(admin, "已开放自助注册")
    finally:
        restore(desk, plan)
    fresh = new_context().new_page()
    fresh.goto(f"{desk.config.base_url}/uc-ui/login")
    expect(fresh.get_by_text("注册新企业")).to_be_visible()
    (now,) = desk.rows("atlas_opscenter", "SELECT enabled, version FROM ops_signup_settings")
    assert (now["enabled"], now["version"]) == (True, plan["version"] + 2)
    kept = desk.rows(
        "atlas_opscenter",
        "SELECT result FROM ops_audit WHERE action = 'signup.settings' AND at >= %(t)s",
        t=began["at"],
    )
    assert [k["result"] for k in kept] == ["OK", "OK"]


@pytest.mark.case("SGN-P04")
def test_sgn_p04(desk: Desk, new_context, console: Console, watch: Watch, screens: Screens) -> None:
    plan = desk.api.get(SETTINGS)
    older = desk.open("改设置之前的", "atlas", first_login=False)
    before = desk.tenant(older)
    page, second = console(f"{UI}/signup"), console(f"{UI}/signup")
    watch(page)
    watch(second, r"PUT .*/signup/settings 返回 409")
    try:
        for one in (page, second):
            button(one, "注册设置").click()
            expect(field(dialog(one, "注册设置"), "试用期")).to_be_visible()
        box = dialog(page, "注册设置")
        field(box, "试用期").fill("7")
        field(box, "人数上限").fill("3")
        box.get_by_text("企业代码与服务条款").click()
        field(box, "服务条款链接").fill("https://example.com/terms")
        screens.take(page, "改注册设置")
        button(box, "保存").click()
        toast(page, "对新注册的企业生效")
        late = dialog(second, "注册设置")
        field(late, "人数上限").fill("4")
        button(late, "保存").click()
        toast(second, "注册设置已被其他人修改")
        screens.take(second, "后保存的")
        form = open_signup(desk, new_context)
        watch(form, *SIGNED_OUT, r"/agents/default 返回 404")
        agree = form.get_by_role("checkbox")
        expect(agree).to_be_visible()
        button(form, "创建企业").click()
        expect(form.get_by_text("请先阅读并同意服务条款")).to_be_visible()
        screens.take(form, "没有同意服务条款")
        agree.check()
        company = sign_up(desk, form, "照新设置注册")
        screens.take(form, "注册成功")
    finally:
        restore(desk, plan)
    now = desk.tenant(company)
    assert now["max_users"] == 3
    left = now["expires_at"] - datetime.now(UTC)
    assert abs(left - timedelta(days=7)) < timedelta(days=1, hours=1)
    assert desk.tenant(older) == before
    page.reload()
    button(page, "注册设置").click()
    box = dialog(page, "注册设置")
    expect(field(box, "试用期")).to_have_value(str(plan["plan"]["valid_days"]))
    expect(field(box, "人数上限")).to_have_value(str(plan["plan"]["max_users"]))
    screens.take(page, "改回去了")
