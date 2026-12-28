from __future__ import annotations

import re
import time
from collections.abc import Callable
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from atlas_itest.browser import (
    PageProblems,
    Screens,
    button,
    choose,
    dialog,
    field,
    fill_sign_in,
    pick,
    row,
    row_action,
    search,
    toast,
)
from atlas_itest.cluster import Cluster
from atlas_itest.company import add_person, grant_role, new_password
from atlas_itest.kit import UC, until
from atlas_itest.walk import quiet
from conftest import (
    BASIC,
    BOSS,
    OPS,
    UI,
    Desk,
    confirm,
    detail,
    head_action,
    head_actions,
    tab,
)
from playwright.sync_api import BrowserContext, Locator, Page, expect

Console = Callable[..., Page]
Watch = Callable[..., PageProblems]
PageAs = Callable[..., Page]
BROWSER_ZONE = ZoneInfo("Asia/Shanghai")
CLOSED_OUT = "企业账号已停用或已到期"
SIGNED_OUT = (r"返回 401", r"auth/(refresh|login) 返回 403")
LAG_S = 330
TENANT_LIST = f"{UI}/tenants"
SEARCH = "搜索企业名称、企业代码"


def open_form(page: Page) -> Locator:
    button(page, "开通企业").click()
    box = dialog(page, "开通企业")
    expect(box).to_be_visible()
    return box


def fill_form(box: Locator, name: str, code: str, account: str = "admin") -> None:
    values = {
        "企业名称": name,
        "企业代码": code,
        "姓名": BOSS,
        "账号": account,
        "邮箱": "admin@example.com",
    }
    for label, value in values.items():
        field(box, label).fill(value)


def wrong(box: Locator) -> list[str]:
    return box.locator(".ant-form-item-explain-error").all_inner_texts()


def once(page: Page, title: str) -> dict[str, str]:
    box = dialog(page, title)
    lines = box.locator(".ops-once-row")
    expect(lines.first).to_be_visible(timeout=60_000)
    found = {}
    for line in lines.all():
        label = line.locator(".ops-muted").inner_text().strip()
        found[label] = line.locator(".ops-mono").inner_text().strip()
    return found


def try_sign_in(new_context: Callable[..., BrowserContext], desk: Desk, code: str, *who: str):
    page = new_context().new_page()
    page.goto(f"{desk.config.base_url}/uc-ui/login")
    fill_sign_in(page, code, *who)
    return page


@pytest.mark.case("TNT-P01")
def test_tnt_p01(desk: Desk, console: Console, companies, watch: Watch, screens: Screens) -> None:
    (began,) = desk.rows("atlas_opscenter", "SELECT now() AS at")
    taken = companies["jia"].code
    page = console(TENANT_LIST)
    watch(page, r"POST .*/tenants 返回 400")
    box = open_form(page)
    button(box, "开通").click()
    expect(box.locator(".ant-form-item-explain-error").first).to_be_visible()
    page.wait_for_timeout(500)
    empty = wrong(box)
    screens.take(page, "什么都不填")
    assert len(empty) == 5, empty
    fill_form(box, f"填错{desk.mark}", "Itest_1")
    button(box, "开通").click()
    page.wait_for_timeout(500)
    assert wrong(box) == ["2–32 位小写字母、数字或 -，以字母开头"]
    fill_form(box, f"填错{desk.mark}", taken)
    button(box, "开通").click()
    expect(box.locator(".ant-alert")).to_contain_text("已存在", timeout=30_000)
    screens.take(page, "代码已存在")
    print("代码重复时说：", box.locator(".ant-alert").inner_text())
    assert field(box, "企业名称").input_value() == f"填错{desk.mark}"
    assert field(box, "邮箱").input_value() == "admin@example.com"
    code = desk.code()
    field(box, "企业代码").fill(code)
    button(box, "开通").click()
    given = once(page, "企业已创建")
    desk.keep(desk.find(code), given["临时密码"])
    same = "SELECT status FROM uc_tenant WHERE code = %(c)s"
    assert desk.rows("atlas_usercenter", same, c=code) == [{"status": "active"}]
    assert len(desk.rows("atlas_usercenter", same, c=taken)) == 1
    kept = desk.rows(
        "atlas_opscenter",
        "SELECT action, result, target FROM ops_audit WHERE at >= %(t)s"
        " AND action = 'tenant.open' AND detail::text LIKE %(c)s",
        t=began["at"],
        c=f"%{taken}%",
    )
    assert kept == [], f"开通失败的那次也记了审计：{kept}"


@pytest.mark.case("TNT-P02")
def test_tnt_p02(desk: Desk, console: Console, new_context, watch: Watch, screens: Screens) -> None:
    page = console(TENANT_LIST, permissions=["clipboard-read", "clipboard-write"])
    watch(page)
    box = open_form(page)
    code = desk.code()
    fill_form(box, f"发给客户{desk.mark}", code)
    button(box, "开通").click()
    given = once(page, "企业已创建")
    temp = given["临时密码"]
    company = desk.keep(desk.find(code), temp)
    assert list(given) == ["登录地址", "企业代码", "管理员账号", "临时密码"]
    assert (given["企业代码"], given["管理员账号"]) == (code, "admin")
    done = dialog(page, "企业已创建")
    expect(done).to_contain_text("关闭后无法再次查看")
    button(done, "复制全部").click()
    expect(button(done, "已复制")).to_be_visible()
    copied = page.evaluate("() => navigator.clipboard.readText()")
    assert all(f"{k}：{v}" in copied for k, v in given.items())
    button(done, "完成").click()
    page.wait_for_url(re.compile(f"/tenants/{company.id}"))
    print(f"开通用了 {desk.settled(company):.0f} 秒")
    pane = tab(page, "操作记录")
    line = row(pane, "开通")
    expect(line).to_contain_text("成功", timeout=20_000)
    line.click()
    steps = page.locator(".ant-drawer-open .ant-timeline-item")
    expect(steps.first).to_be_visible()
    unfinished = [s.inner_text() for s in steps.all() if not s.locator("[class*=green]").count()]
    screens.take(page, "开通的每一步")
    assert unfinished == []
    seen = page.locator("body").inner_text()
    page.locator(".ant-drawer-open .ant-drawer-close").click()
    for name in ("基本信息", "应用", "配额", "模型"):
        tab(page, name)
        quiet(page)
        seen += page.locator("body").inner_text()
    assert temp not in seen

    mine = try_sign_in(new_context, desk, code, "admin", temp)
    watch(mine, *SIGNED_OUT)
    expect(mine.get_by_role("heading", name="设置新密码")).to_be_visible()
    password = new_password()
    current = field(mine, "当前密码（临时密码）")
    if current.count():
        current.fill(temp)
    field(mine, "新密码").fill(password)
    field(mine, "确认新密码").fill(password)
    button(mine, "设置并进入").click()
    mine.wait_for_url(lambda now: "/change-password" not in now)
    mine.wait_for_load_state("networkidle")
    screens.take(mine, "丙管理员进来了")
    (opened,) = desk.kinds(company, "OPEN")
    assert (opened["status"], opened["initiator"]) == ("DONE", "OPERATOR")
    assert temp not in str(opened["params"])
    done_steps = desk.rows(
        "atlas_opscenter",
        "SELECT system, status, last_error, result::text AS result FROM ops_operation_step"
        " WHERE operation_uuid = %(o)s ORDER BY seq",
        o=opened["operation_uuid"],
    )
    assert {(s["status"], s["last_error"]) for s in done_steps} == {("DONE", None)}, done_steps
    assert temp not in str(done_steps)


@pytest.mark.case("TNT-P03")
def test_tnt_p03(desk: Desk, console: Console, new_context, watch: Watch, screens: Screens) -> None:
    company = desk.open("补发密码", first_login=False)
    old = company.people[BOSS].password
    page = console(f"{TENANT_LIST}/{company.id}")
    watch(page, r"admin-password 返回 400")
    head_action(page, "重置管理员密码")
    ask = page.locator(".ant-modal-confirm")
    button(ask, "重置").click()
    given = once(page, "管理员密码已重置")
    assert list(given) == ["企业代码", "临时密码"]
    assert given["临时密码"] != old
    screens.take(page, "新的临时密码")
    button(dialog(page, "管理员密码已重置"), "完成").click()
    mine = try_sign_in(new_context, desk, company.code, "admin", old)
    expect(mine.locator(".ant-alert")).to_contain_text("企业代码、账号或密码错误")
    fill_sign_in(mine, company.code, "admin", given["临时密码"])
    expect(mine.get_by_role("heading", name="设置新密码")).to_be_visible()
    password = new_password()
    if field(mine, "当前密码（临时密码）").count():
        field(mine, "当前密码（临时密码）").fill(given["临时密码"])
    field(mine, "新密码").fill(password)
    field(mine, "确认新密码").fill(password)
    button(mine, "设置并进入").click()
    mine.wait_for_url(lambda now: "/change-password" not in now)
    page.reload()
    quiet(page)
    head_action(page, "重置管理员密码")
    button(page.locator(".ant-modal-confirm"), "重置").click()
    said = page.locator(".ant-message-notice").last
    expect(said).to_be_visible()
    print("登录过以后再补发：", said.inner_text())
    screens.take(page, "登录过不能补发")
    expect(said).to_contain_text("登录过")
    flags = desk.rows(
        "atlas_usercenter",
        "SELECT c.must_change_password FROM uc_user_credential c JOIN uc_user u"
        " ON u.uuid = c.user_uuid WHERE u.tenant_uuid = %(t)s AND u.account = 'admin'",
        t=company.id,
    )
    assert flags == [{"must_change_password": False}]
    kept = desk.audits(company, "tenant.reissue_admin_password")
    assert given["临时密码"] not in str(kept)
    assert [k["result"] for k in kept] == ["OK"], kept


def day_after(days: int) -> str:
    return (datetime.now(BROWSER_ZONE) + timedelta(days=days)).strftime("%Y-%m-%d")


@pytest.mark.case("TNT-P04")
def test_tnt_p04(
    desk: Desk, console: Console, page_as: PageAs, watch: Watch, screens: Screens
) -> None:
    company = desk.open("到期", "atlas")
    before = desk.boss(company).get(f"{UC}/users")["total"]
    page = console(TENANT_LIST)
    watch(page)
    mine = page_as(company, BOSS, "/uc-ui/users")

    def expire(on: str) -> Locator:
        search(page, SEARCH, company.code)
        line = row(page, company.code)
        row_action(page, line, "编辑")
        box = dialog(page, "编辑企业")
        field(box, "到期日期").fill(on)
        button(box, "保存").click()
        expect(box).to_have_count(0)
        return line

    soon = day_after(10)
    line = expire(soon)
    expect(line).to_contain_text("剩余 10 天")
    expect(line).to_contain_text(soon)
    pick(page, "状态", "即将到期")
    expect(row(page, company.code)).to_have_count(1)
    screens.take(page, "即将到期")
    page.goto(f"{desk.config.base_url}{TENANT_LIST}")
    line = expire(day_after(-1))
    expect(line).to_contain_text("已到期")
    screens.take(page, "已到期")

    def out() -> bool:
        mine.reload()
        mine.wait_for_timeout(2500)
        return "/uc-ui/login" in mine.url

    print(f"到期以后 {until(out, LAG_S, 5):.0f} 秒转到登录页")
    fill_sign_in(mine, company.code, "admin", company.people[BOSS].password)
    expect(mine.locator(".ant-alert")).to_contain_text(CLOSED_OUT)
    screens.take(mine, "到期不能登录")
    line = expire("")
    expect(line).to_contain_text("正常")
    expect(line).to_contain_text("长期有效")

    def back() -> bool:
        fill_sign_in(mine, company.code, "admin", company.people[BOSS].password)
        mine.wait_for_timeout(2500)
        return "/uc-ui/login" not in mine.url

    print(f"延期以后 {until(back, LAG_S, 5):.0f} 秒能登录")
    assert desk.boss(company).get(f"{UC}/users")["total"] == before
    now = desk.tenant(company)
    assert (now["status"], now["expires_at"]) == ("active", None)
    assert [a["result"] for a in desk.audits(company, "tenant.update")] == ["OK"] * 3


@pytest.mark.case("TNT-P05")
def test_tnt_p05(desk: Desk, console: Console, new_context, watch: Watch, screens: Screens) -> None:
    company = desk.open("停用恢复", "atlas")
    boss = desk.boss(company)
    for n in (1, 2):
        add_person(desk.config, company, boss, f"丙成员{n}", f"person{n}", active=False)
    grant_role(boss, company.people["丙成员1"].id, "atlas", "ATLAS_BUILDER")
    people = (
        "SELECT uuid, status FROM uc_user WHERE tenant_uuid = %(t)s AND user_type = 'human'"
        " ORDER BY uuid"
    )
    grants = "SELECT uuid FROM uc_grant WHERE tenant_uuid = %(t)s ORDER BY uuid"
    before = [desk.rows("atlas_usercenter", q, t=company.id) for q in (people, grants)]
    assert (len(before[0]), len(before[1]) > 0) == (3, True)
    page = console(f"{TENANT_LIST}/{company.id}")
    watch(page)
    head_action(page, "停用")
    confirm(page, "停用「", "停用", "欠费")
    expect(page.locator("h1")).to_contain_text("已停用", timeout=60_000)
    expect(detail(page, "停用原因")).to_have_text("欠费")
    screens.take(page, "已停用")
    mine = try_sign_in(new_context, desk, company.code, "admin", company.people[BOSS].password)
    expect(mine.locator(".ant-alert")).to_contain_text(CLOSED_OUT)
    screens.take(mine, "停用不能登录")
    desk.settled(company)
    head_action(page, "恢复")
    toast(page, "正在恢复")
    expect(page.locator("h1")).to_contain_text("正常", timeout=60_000)

    def back() -> bool:
        fill_sign_in(mine, company.code, "admin", company.people[BOSS].password)
        mine.wait_for_timeout(2500)
        return "/uc-ui/login" not in mine.url

    print(f"恢复以后 {until(back, LAG_S, 5):.0f} 秒能登录")
    desk.settled(company)
    assert [desk.rows("atlas_usercenter", q, t=company.id) for q in (people, grants)] == before
    pane = tab(page, "操作记录")
    for what in ("停用", "恢复"):
        line = row(pane, what)
        expect(line).to_have_count(1)
        expect(line).to_contain_text("成功", timeout=20_000)
        expect(line).to_contain_text("管理员")
        assert len(re.findall(r"\d{4}-\d\d-\d\d", line.inner_text())) == 2
    screens.take(page, "操作记录")
    assert desk.tenant(company)["status"] == "active"
    (stopped,) = desk.kinds(company, "SUSPEND")
    assert (stopped["status"], stopped["reason"]) == ("DONE", "欠费")
    assert [r["status"] for r in desk.kinds(company, "RESUME")] == ["DONE"]


@pytest.mark.case("TNT-P06")
def test_tnt_p06(desk: Desk, console: Console, watch: Watch, screens: Screens) -> None:
    company = desk.open("要关掉的", "atlas")
    page = console(f"{TENANT_LIST}/{company.id}")
    watch(page, r"POST .*/tenants 返回 400", r"GET .*/tenants/[0-9a-f-]+ 返回 404")
    assert "关闭企业" not in head_actions(page)
    head_action(page, "停用")
    confirm(page, "停用「", "停用", "测完了")
    expect(page.locator("h1")).to_contain_text("已停用", timeout=60_000)
    desk.settled(company)
    page.reload()
    quiet(page)
    head_action(page, "关闭企业")
    box = dialog(page, "关闭「")
    expect(box).to_contain_text("不能恢复")
    box.locator("input").fill("itest-wrong")
    expect(button(box, "关闭企业")).to_be_disabled()
    screens.take(page, "代码输错")
    box.locator("input").fill(company.code)
    button(box, "关闭企业").click()
    expect(page.locator("h1")).to_contain_text(re.compile(r"关闭中 \d+/\d+|已关闭"))
    screens.take(page, "关闭中")
    print(f"关闭用了 {desk.settled(company):.0f} 秒")
    unlike = []
    page.reload()
    page.wait_for_timeout(3000)
    screens.take(page, "关闭完以后的详情")
    if not page.locator("h1").filter(has_text="已关闭").count():
        unlike.append(f"详情页：{page.locator('main').inner_text()[:80]}")
    page.goto(f"{desk.config.base_url}{TENANT_LIST}")
    pick(page, "状态", "已关闭")
    search(page, SEARCH, company.code)
    if not row(page, company.code).count():
        unlike.append("按「已关闭」筛选找不到它")
    screens.take(page, "已关闭的列表")
    page.goto(f"{desk.config.base_url}{TENANT_LIST}")
    box = open_form(page)
    fill_form(box, f"再用一次{desk.mark}", company.code)
    button(box, "开通").click()
    said = box.locator(".ant-alert").or_(dialog(page, "企业已创建"))
    expect(said.first).to_be_visible(timeout=30_000)
    if dialog(page, "企业已创建").count():
        unlike.append("同一个企业代码又能开通")
        desk.keep(desk.find(company.code), "")
    screens.take(page, "再用同一个代码")
    left = "SELECT status FROM uc_tenant WHERE uuid = %(t)s"
    if desk.rows("atlas_usercenter", left, t=company.id) != [{"status": "closed"}]:
        unlike.append("用户中心里没有状态是已关闭的这一行")
    users = "SELECT count(*) AS n FROM uc_user WHERE tenant_uuid = %(t)s"
    assert desk.rows("atlas_usercenter", users, t=company.id) == [{"n": 0}]
    assert [r["status"] for r in desk.kinds(company, "CLOSE")] == ["DONE"]
    assert unlike == []


@pytest.mark.case("TNT-P07")
def test_tnt_p07(
    desk: Desk, console: Console, page_as: PageAs, watch: Watch, screens: Screens
) -> None:
    company = desk.open("开关应用", *BASIC, "teamflow")
    held = (
        "SELECT g.uuid FROM uc_grant g JOIN uc_role r ON r.uuid = g.role_uuid"
        " JOIN uc_app a ON a.uuid = r.app_uuid"
        " WHERE g.tenant_uuid = %(t)s AND a.code = 'teamflow' ORDER BY g.uuid"
    )
    before = desk.rows("atlas_usercenter", held, t=company.id)
    assert before, "首个管理员没有 AI TeamFlow 的角色"
    mine = page_as(company, BOSS, "/uc-ui/me")
    link = mine.locator("a[href*='/teamflow-ui']")

    def offered() -> bool:
        mine.goto(f"{desk.config.base_url}/uc-ui/me")
        quiet(mine)
        mine.get_by_role("button", name="切换应用").click()
        mine.wait_for_timeout(800)
        return link.count() > 0

    assert offered()
    link.first.click()
    mine.wait_for_url(re.compile("/teamflow-ui"))
    quiet(mine)
    screens.take(mine, "能进去")
    page = console(f"{TENANT_LIST}/{company.id}")
    watch(page)
    switch = tab(page, "应用").get_by_role("switch", name="启用 AI TeamFlow")
    expect(switch).to_be_checked()
    switch.click()
    toast(page, "已停用")
    print(f"停用以后 {until(lambda: not offered(), LAG_S, 5):.0f} 秒切换应用里没有了")
    screens.take(mine, "切换应用里没有")

    def shut() -> bool:
        mine.goto(f"{desk.config.base_url}/teamflow-ui/")
        mine.wait_for_timeout(2500)
        text = mine.locator("body").inner_text()
        return bool(re.search("没有权限|无访问权限|未开通|没有开通", text))

    print(f"直接输入地址，{until(shut, LAG_S, 5):.0f} 秒后说明没有权限")
    screens.take(mine, "直接输入地址")
    switch.click()
    toast(page, "已启用")

    def entered() -> bool:
        mine.goto(f"{desk.config.base_url}/teamflow-ui/")
        mine.wait_for_timeout(2500)
        text = mine.locator("body").inner_text()
        return "流程" in text and not re.search("没有权限|无访问权限|未开通", text)

    print(f"重新启用 {until(entered, LAG_S, 5):.0f} 秒后能进去")
    status = desk.rows(
        "atlas_usercenter",
        "SELECT ta.status FROM uc_tenant_app ta JOIN uc_app a ON a.uuid = ta.app_uuid"
        " WHERE ta.tenant_uuid = %(t)s AND a.code = 'teamflow'",
        t=company.id,
    )
    assert status == [{"status": "active"}]
    assert desk.rows("atlas_usercenter", held, t=company.id) == before


@pytest.mark.case("TNT-P08")
def test_tnt_p08(desk: Desk, console: Console, companies, watch: Watch, screens: Screens) -> None:
    company, other = desk.open("配额", *BASIC), companies["yi"]
    kept = "SELECT running_runs, is_default FROM tenant_capacity WHERE tenant_uuid = %(t)s"
    before = [desk.rows("atlas", kept, t=c.id) for c in (company, other)]
    page = console(f"{TENANT_LIST}/{company.id}")
    watch(page)
    pane = tab(page, "配额")
    line = row(pane, "并发对话").first
    usual = line.locator("td").nth(3).inner_text()
    button(line, "调整").click()
    box = dialog(page, "调整配额：Atlas")
    box.locator("input").first.fill("1")
    button(box, "保存").click()
    toast(page, "已保存")
    expect(line.locator("td").nth(3)).to_have_text("1")
    expect(line).to_contain_text("自定义")
    screens.take(page, "单独调过")
    assert desk.rows("atlas", kept, t=company.id) == [{"running_runs": 1, "is_default": False}]
    page.goto(f"{desk.config.base_url}{TENANT_LIST}/{other.id}")
    line = row(tab(page, "配额"), "并发对话").first
    expect(line.locator("td").nth(3)).to_have_text(usual)
    page.goto(f"{desk.config.base_url}{TENANT_LIST}/{company.id}")
    line = row(tab(page, "配额"), "并发对话").first
    button(line, "恢复默认").click()
    toast(page, "已恢复默认配额")
    expect(line.locator("td").nth(3)).to_have_text(usual)
    expect(line.locator(".ant-tag")).to_have_text("默认")
    now = [desk.rows("atlas", kept, t=c.id) for c in (company, other)]
    assert [r["is_default"] for r in now[0]] == [True]
    assert now[1] == before[1]


@pytest.mark.case("TNT-P09")
def test_tnt_p09(
    desk: Desk, console: Console, page_as: PageAs, watch: Watch, screens: Screens
) -> None:
    bare = {
        "modelgateway": {"default_models": False},
        "atlas": {"general_agent": False, "service_models": False},
    }
    company = desk.open("单独给模型", *BASIC, setup=bare)
    page = console(f"{TENANT_LIST}/{company.id}")
    watch(page)
    pane = tab(page, "模型")
    expect(pane.get_by_text("暂无模型")).to_be_visible()
    button(pane, "添加模型").click()
    box = dialog(page, "添加模型")
    choose(page, box.locator(".ant-select"), desk.config.chat_model)
    button(box, "添加").click()
    toast(page, "已添加")
    line = row(pane, desk.config.chat_model)
    expect(line).to_contain_text("运营添加")
    button(line, "调整限制").click()
    box = dialog(page, "调用限制")
    field(box, "每分钟调用次数").fill("5")
    button(box, "保存").click()
    toast(page, "已保存")
    expect(line).to_contain_text("每分钟 5 次")
    screens.take(page, "加了模型并限量")
    mine = page_as(company, BOSS, "/atlas-ui/models")
    shown = mine.get_by_text(re.compile("Qwen4 35B|qwen4-35b")).first

    def visible() -> bool:
        mine.reload()
        quiet(mine)
        return shown.count() > 0

    print(f"丙管理员 {until(visible, LAG_S, 5):.0f} 秒后看到模型")
    screens.take(mine, "丙管理员看得到")
    row_action(page, line, "移除")
    ask = page.locator(".ant-modal-confirm")
    expect(ask).to_contain_text("调用失败")
    button(ask, "移除").click()
    toast(page, "已移除")
    expect(line).to_have_count(0)
    print(f"移除以后 {until(lambda: not visible(), LAG_S, 5):.0f} 秒看不到了")
    screens.take(mine, "丙管理员看不到了")
    left = "SELECT count(*) AS n FROM gw_market_adoption WHERE tenant_uuid = %(t)s"
    assert desk.rows("atlas_modelgateway", left, t=company.id) == [{"n": 0}]
    audits = desk.rows(
        "atlas_opscenter",
        "SELECT action, module, result, tenant_uuid FROM ops_audit WHERE module = 'OpsModel'"
        " AND (tenant_uuid = %(t)s OR detail::text LIKE %(l)s OR target LIKE %(l)s) ORDER BY id",
        t=company.id,
        l=f"%{company.id}%",
    )
    print("模型的审计：", [(a["action"], a["result"]) for a in audits])
    assert [a["result"] for a in audits] == ["OK"] * 3, audits


@pytest.mark.case("TNT-P10")
def test_tnt_p10(
    desk: Desk, console: Console, page_as: PageAs, watch: Watch, screens: Screens
) -> None:
    company = desk.open("补初始化", *BASIC, setup={"atlas": {"general_agent": False}})
    agents = "SELECT name, status FROM agent WHERE tenant_uuid = %(t)s"
    assert desk.rows("atlas", agents, t=company.id) == []
    page = console(f"{TENANT_LIST}/{company.id}")
    watch(page)
    said = []
    for turn in (1, 2):
        page.reload()
        quiet(page)
        head_action(page, "补充初始化内容")
        box = dialog(page, "补充初始化内容")
        box.get_by_role("checkbox", name="通用助手").check()
        button(box, "开始").click()
        toast(page, "已开始初始化")
        desk.settled(company)
        lines = row(tab(page, "操作记录"), "初始化")
        expect(lines).to_have_count(turn)
        expect(lines.first).to_contain_text("成功", timeout=20_000)
        lines.first.click()
        steps = page.locator(".ant-drawer-open .ant-timeline")
        expect(steps).to_contain_text("通用助手")
        said.append(steps.inner_text())
        screens.take(page, f"第{turn}次补充")
        page.locator(".ant-drawer-open .ant-drawer-close").click()
    print("两次的结果：", said)
    assert "已完成" in said[0] and "已存在" in said[1]
    assert [a["status"] for a in desk.rows("atlas", agents, t=company.id)] == ["enabled"]
    assert [k["status"] for k in desk.kinds(company, "SETUP")] == ["DONE", "DONE"]
    mine = page_as(company, BOSS, "/atlas-ui/agents")
    expect(mine.get_by_text("通用助手", exact=True).first).to_be_visible(timeout=20_000)
    screens.take(mine, "只有一个通用助手")


@pytest.mark.case("TNT-P12")
def test_tnt_p12(desk: Desk, console: Console, companies, watch: Watch, screens: Screens) -> None:
    page = console(TENANT_LIST)
    watch(page)
    lines = page.locator("tbody tr.ant-table-row")
    wrong_counts = []
    for state, name in {
        "active": "正常",
        "expiring": "即将到期",
        "suspended": "已停用",
        "closed": "已关闭",
    }.items():
        pick(page, "状态", name)
        quiet(page)
        page.wait_for_timeout(1000)
        total = page.locator(".ant-pagination-total-text")
        counts = desk.api.get(f"{OPS}/tenants")["counts"]
        shown = int(re.sub(r"\D", "", total.inner_text())) if total.count() else lines.count()
        if shown != counts[state]:
            wrong_counts.append((name, shown, counts[state]))
        if not shown:
            expect(page.get_by_text("没有符合条件的企业")).to_be_visible()
    screens.take(page, "按状态筛选")
    assert wrong_counts == []
    page.goto(f"{desk.config.base_url}{TENANT_LIST}")
    jia = companies["jia"]
    for typed in (jia.name[:5], jia.code):
        search(page, SEARCH, typed)
        expect(row(page, jia.code)).to_have_count(1)
    search(page, SEARCH, "没有这个企业")
    expect(page.get_by_text("没有符合条件的企业")).to_be_visible()
    page.goto(f"{desk.config.base_url}{TENANT_LIST}")
    quiet(page)
    first = lines.all_inner_texts()
    later = page.locator(".ant-pagination-item-2")
    if later.count():
        later.click()
        page.wait_for_timeout(1500)
        assert not set(first) & set(lines.all_inner_texts())
        screens.take(page, "第二页")
    else:
        print(f"一共 {len(first)} 家，不到一页，没有第二页")


@pytest.mark.case("TNT-P11")
def test_tnt_p11(
    desk: Desk, console: Console, cluster: Cluster, watch: Watch, screens: Screens
) -> None:
    page = console(TENANT_LIST)
    watch(page)
    with cluster.stopped("atlas-skill"):
        box = open_form(page)
        code = desk.code()
        fill_form(box, f"开到一半{desk.mark}", code)
        button(box, "开通").click()
        given = once(page, "企业已创建")
        assert given["临时密码"]
        company = desk.keep(desk.find(code), given["临时密码"])
        screens.take(page, "拿到临时密码")
        page.goto(f"{desk.config.base_url}{TENANT_LIST}")
        search(page, SEARCH, code)
        line = row(page, code)
        expect(line).to_contain_text(re.compile(r"开通(中|重试中|失败) \d+/\d+"))
        print("列表里：", line.inner_text().replace("\n", " / "))
        screens.take(page, "列表里的进度")
        page.goto(f"{desk.config.base_url}{TENANT_LIST}/{company.id}")
        alert = page.locator("main .ant-alert").filter(has_text="自动重试")
        began = time.monotonic()
        expect(alert).to_be_visible(timeout=300_000)
        print(f"{time.monotonic() - began:.0f} 秒后写着：", alert.inner_text())
        expect(alert).to_contain_text("技能")
        screens.take(page, "详情顶部")
        alert.get_by_text("查看进度").click()
        row(page, "开通").first.click()
        shown = page.locator(".ant-drawer-open").last
        expect(shown).to_contain_text(re.compile("自动重试|重试"))
        print("进度：", shown.inner_text().replace("\n", " / "))
        screens.take(page, "卡在哪一步")
        page.keyboard.press("Escape")
    alert.get_by_text("立即重试", exact=True).click()
    toast(page, "正在重试")
    print(f"恢复以后 {desk.settled(company):.0f} 秒做完")
    page.reload()
    expect(page.locator("h1")).to_contain_text("正常")
    expect(page.locator("main .ant-alert").filter(has_text="开通未完成")).to_have_count(0)
    screens.take(page, "做完了")
    (opened,) = desk.kinds(company, "OPEN")
    assert opened["status"] == "DONE"
    steps = desk.rows(
        "atlas_opscenter",
        "SELECT system, status, attempts FROM ops_operation_step"
        " WHERE operation_uuid = %(o)s ORDER BY id",
        o=opened["operation_uuid"],
    )
    print("各步：", [(s["system"], s["attempts"]) for s in steps])
    assert {s["status"] for s in steps} == {"DONE"}
    tries = {s["system"]: s["attempts"] for s in steps}
    assert tries.pop("skill") > 1
    assert max(tries.values()) <= 1
