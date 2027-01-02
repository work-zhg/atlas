from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

import pytest
from atlas_itest.browser import PageProblems, Screens, button, dialog, fill_sign_in, sign_in_page
from atlas_itest.company import Company, Person
from atlas_itest.kit import until
from atlas_itest.walk import PHONE, Walk, quiet
from conftest import (
    ADMIN,
    ATLAS,
    BUILDER,
    MEMBER,
    OTHER_ADMIN,
    UI,
    WORKER,
    Chat,
    Lab,
    goto,
)
from playwright.sync_api import BrowserContext, Page, Route, expect

Ui = Callable[[str, str], Page]
Watch = Callable[..., PageProblems]
NewContext = Callable[..., BrowserContext]
FLAT = {
    "首页": "/",
    "智能体": "/agents",
    "已归档的智能体": "/agents?view=archived",
    "定时任务": "/tasks",
    "新建定时任务": "/tasks/new?template=blank",
    "通知": "/notifications",
    "工作空间": "/workspace",
    "我的设备": "/devices",
    "我的凭据": "/credentials",
    "共享凭据": "/credentials/shared",
    "知识库": "/knowledge",
    "MCP 服务": "/mcp",
    "连接 MCP 服务": "/mcp/connect",
    "API Key": "/mcp/keys",
    "个性化": "/me",
    "记忆": "/memories",
    "模型": "/models",
    "模型市场": "/models/market",
    "模型账号": "/models/accounts",
    "模型 Key 管理": "/models/keys",
    "模型接入 Key": "/models/client-keys",
    "技能广场": "/skills",
    "上传技能": "/skills/upload",
    "技能市场": "/skills/market",
    "我上传的技能": "/skills/mine",
    "技能审批": "/skills/review",
    "企业设置": "/settings",
    "企业参数": "/settings/configs",
    "统一指令": "/settings/instructions",
}
CLOSED = {
    "模型账号": "/models/accounts",
    "企业设置": "/settings",
    "企业参数": "/settings/configs",
    "技能审批": "/skills/review",
}


def inner_pages(lab: Lab) -> dict[str, str]:
    api = lab.admin
    found: dict[str, str] = {}
    agent = lab.agent("看页面", owner=ADMIN, readers=())
    found["智能体编辑"] = f"/agents/{agent.id}"
    found["对话"] = f"/chat/{lab.chatted(ADMIN, agent, '只回复「收到」')}"
    task = lab.task(ADMIN, agent, "看页面", "只回复「收到」")
    found["定时任务详情"], found["编辑定时任务"] = f"/tasks/{task}", f"/tasks/{task}/edit"
    worker = lab.agent("看凭据", owner=ADMIN, readers=(), subject="agent")
    found["数字员工凭据"] = f"/credentials/agents/{worker.id}"
    sets = api.get("/knowledge/v1/knowledge-sets")["data"]
    if sets:
        found["知识集"] = f"/knowledge/sets/{sets[0]['id']}"
    shelves = [d for d in api.get("/knowledge/v1/datasets", limit=100)["data"]]
    filled = [d for d in shelves if d["document_count"]]
    if filled:
        base = f"/knowledge/v1/datasets/{filled[0]['id']}/documents"
        doc = api.get(base, limit=1)["data"][0]
        found["知识库详情"] = f"/knowledge/{filled[0]['id']}"
        found["文档"] = f"/knowledge/{filled[0]['id']}/documents/{doc['id']}"
    services = api.get("/mcp/api/v1/services")
    for status, where, path in (
        ("enabled", "MCP 服务详情", "/mcp/services"),
        ("draft", "接着连接 MCP 服务", "/mcp/connect"),
    ):
        one = next((s["name"] for s in services if s["status"] == status), None)
        if one:
            found[where] = f"{path}/{one}"
    return found


@pytest.mark.case("UIX-P01")
def test_uix_p01(lab: Lab, ui: Ui, screens: Screens) -> None:
    pages = FLAT | inner_pages(lab)
    walk = Walk(ui(ADMIN, "/"), screens, f"{lab.config.base_url}{UI}")
    wrong = walk.all(pages)
    assert wrong == [], "\n".join(wrong)


@pytest.mark.case("UIX-P02")
def test_uix_p02(
    lab: Lab, companies: Any, page_as: Callable[[Company, str, str], Page], screens: Screens
) -> None:
    page = page_as(companies["yi"], OTHER_ADMIN, f"{UI}/")
    walk = Walk(page, screens, f"{lab.config.base_url}{UI}")
    bare = []
    for where, path in FLAT.items():
        walk.visit(where, path)
        empty = page.locator(".ant-empty-description:visible, [class*='empty']:visible")
        said = [t.strip() for t in empty.all_inner_texts() if t.strip()]
        print(f"{where}：{said}")
        if any(t in ("暂无数据", "No data") for t in said):
            bare.append(f"{where}：只写了「{said[0]}」，没说下一步做什么")
    assert walk.wrong + bare == [], "\n".join(walk.wrong + bare)


def phone(lab: Lab, new_context: NewContext, who: str, path: str) -> Page:
    context = new_context(PHONE, has_touch=True, is_mobile=True)
    url = f"{lab.config.base_url}{UI}{path}"
    return sign_in_page(context, url, lab.company.code, lab[who])


@pytest.mark.case("UIX-P03")
def test_uix_p03(lab: Lab, new_context: NewContext, screens: Screens) -> None:
    agent = lab.agent("手机", WORKER, ["filesystem"], mode="manual")
    old = lab.chatted(MEMBER, agent, "不用工具，只回复「收到」")
    page = phone(lab, new_context, MEMBER, "/")
    walk = Walk(page, screens, f"{lab.config.base_url}{UI}")
    pages = {n: FLAT[n] for n in ("首页", "智能体", "知识库", "工作空间")}
    walk.all(pages | {"对话": f"/chat/{old}"}, deep=False)
    chat = Chat(page)
    chat.box.fill(f"写一个文件 {lab.mark}.txt，内容是「一」，然后只回复「写好了」")
    chat.send_button.tap()
    yes = button(chat.approvals.last, "批准执行")
    expect(yes).to_be_visible(timeout=180_000)
    walk.look("手机上批准")
    yes.tap()
    until(lambda: lab.runs(old)[-1]["status"] == "succeeded", 180, 2)
    walk.look("批准以后")
    (kept,) = lab.approvals(lab.runs(old)[-1]["uuid"])
    assert kept["status"] == "approved"
    assert walk.wrong == [], "\n".join(walk.wrong)


@pytest.mark.case("UIX-P05")
def test_uix_p05(lab: Lab, new_context: NewContext, screens: Screens) -> None:
    who = lab.person("会过期", {"atlas": "ATLAS_MEMBER"})
    agent = lab.agent("登录回来", readers=(who,))
    thread = lab.chatted(who, agent, "只回复「收到」")
    page = new_context().new_page()
    url = f"{lab.config.base_url}{UI}/chat/{thread}"
    page.goto(url)
    expect(page).to_have_url(re.compile("/uc-ui/login"))
    person: Person = lab[who]
    fill_sign_in(page, lab.company.code, person.account, person.password)
    page.wait_for_url(lambda now: "/uc-ui/login" not in now)
    quiet(page)
    back = page.url
    screens.take(page, "登录以后")
    if thread not in back:
        page.goto(url)
    chat = Chat(page)
    expect(chat.answers).to_have_count(1)
    before = len(sessions(lab, person))
    draft = f"这句话不能丢 {lab.mark}"
    chat.box.fill(draft)
    other = page.context.new_page()
    other.goto(f"{lab.config.base_url}{UI}/agents")
    other.get_by_role("button", name="我的账号").click()
    other.get_by_text("退出登录").click()
    expect(other).to_have_url(re.compile("/uc-ui/login"))
    until(lambda: len(sessions(lab, person)) == before - 1, 30, 2)
    chat.send_button.click()
    page.wait_for_timeout(15_000)
    screens.take(page, "退出以后点发送")
    moved = "/uc-ui/login" in page.url
    if not moved:
        page.reload()
        expect(page).to_have_url(re.compile("/uc-ui/login"))
    fill_sign_in(page, lab.company.code, person.account, person.password)
    page.wait_for_url(lambda now: "/uc-ui/login" not in now)
    quiet(page)
    screens.take(page, "过期后重新登录")
    kept = page.locator("textarea").first.input_value() if page.locator("textarea").count() else ""
    wrong = [] if moved else ["登录没了以后点发送，没有转到登录页"]
    if thread not in back:
        wrong.append(f"没登录直接打开会话，登录后到了 {back}")
    if thread not in page.url:
        wrong.append(f"过期后重新登录，到了 {page.url}")
    if draft not in kept:
        wrong.append("过期前输入的文字没有了")
    assert wrong == []


def sessions(lab: Lab, person: Person) -> list[dict[str, Any]]:
    return lab.rows(
        "SELECT 1 FROM uc_session WHERE user_uuid = %(u)s", "atlas_usercenter", u=person.id
    )


@pytest.mark.case("UIX-P06")
def test_uix_p06(lab: Lab, ui: Ui, screens: Screens) -> None:
    page = ui(MEMBER, "/")
    quiet(page)
    wrong = []
    page.get_by_role("button", name=re.compile("更多")).first.hover()
    page.wait_for_timeout(500)
    screens.take(page, "成员的菜单")
    menu = page.locator("body").inner_text()
    wrong += [f"菜单里有「{word}」" for word in ("模型账号", "企业设置") if word in menu]
    goto(lab, page, "/skills")
    skills = page.get_by_role("complementary", name="技能菜单")
    expect(skills).to_contain_text("技能广场")
    if "待审批" in skills.inner_text():
        wrong.append("菜单里有「待审批」")
    goto(lab, page, "/agents")
    quiet(page)
    if button(page, "创建智能体").count():
        wrong.append("有「创建智能体」按钮")
    seen = PageProblems(page)
    for where, path in CLOSED.items():
        goto(lab, page, path)
        quiet(page)
        screens.take(page, where)
        said = page.locator("body").inner_text()
        if not re.search("没有.{0,8}权限|无权|只有.{0,12}能", said):
            wrong.append(f"{where}：没有说明没有权限（现在在 {page.url}）")
        broken = [p for p in seen.take() if "返回 403" not in p]
        wrong += [f"{where}：{p}" for p in broken]
    api = lab.api(MEMBER)
    assert api.status("GET", "/model/api/v1/accounts") == 403
    general = api.status("POST", f"{ATLAS}/tenant-settings/general-agent")
    if general != 403:
        wrong.append(f"重建通用助手的接口返回 {general}，不是 403")
    assert wrong == [], "\n".join(wrong)


@pytest.mark.case("UIX-P07")
def test_uix_p07(lab: Lab, ui: Ui, screens: Screens) -> None:
    page = ui(ADMIN, "/")
    leaving: list[str] = []
    page.on("dialog", lambda d: (leaving.append(d.type), d.accept()))
    made = lab.admin.post(
        "/knowledge/v1/knowledge-sets", {"name": lab.named("没保存"), "description": "测试"}
    )
    wrong = []
    places = {
        "知识集设置": (f"/knowledge/sets/{made['id']}", "设置"),
        "统一指令": ("/settings/instructions", ""),
    }
    for where, (path, tab) in places.items():
        goto(lab, page, path)
        quiet(page)
        if tab:
            page.get_by_role("tab", name=tab).click()
        area = page.locator("textarea:visible").first
        half = f"改了一半 {lab.mark}"
        area.click()
        area.fill(half)
        page.get_by_role("link", name="知识库").first.click()
        page.wait_for_timeout(1500)
        asked = page.locator(".ant-modal-confirm:visible")
        screens.take(page, f"{where}没保存就离开")
        if not asked.count():
            wrong.append(f"{where}：改了没保存就离开，没有提醒")
            continue
        button(asked, "留在这里").click()
        expect(area).to_have_value(half)
        leaving.clear()
        goto(lab, page, "/knowledge")
        if leaving != ["beforeunload"]:
            wrong.append(f"{where}：改了没保存就关闭页面，浏览器没有提醒")
    assert wrong == [], "\n".join(wrong)


BROKEN = {
    "智能体": ("/agents", re.compile(r"/atlas/v1/agents(\?|$)")),
    "知识库": ("/knowledge", re.compile(r"/knowledge/v1/knowledge-sets(\?|$)")),
    "技能": ("/skills", re.compile(r"/skill/api/v1/skills(\?|$)")),
    "MCP": ("/mcp", re.compile(r"/mcp/api/v1/services(\?|$)")),
}


def fail(route: Route) -> None:
    body = '{"code": "INTERNAL", "message": "系统忙不过来了，请稍后再试", "details": {}}'
    route.fulfill(status=500, content_type="application/json", body=body)


@pytest.mark.case("UIX-P08")
def test_uix_p08(lab: Lab, ui: Ui, screens: Screens) -> None:
    page = ui(BUILDER, "/")
    wrong = []
    for where, (path, api) in BROKEN.items():
        page.route(api, fail)
        goto(lab, page, path)
        page.wait_for_timeout(9000)
        said = page.locator("body").inner_text()
        screens.take(page, f"{where}出错")
        again = page.locator("button:visible").filter(has_text=re.compile(r"重\s*试"))
        if "系统忙不过来了" not in said:
            wrong.append(f"{where}：没有说明系统忙")
        page.unroute(api)
        if not again.count():
            wrong.append(f"{where}：没有重试按钮")
            continue
        again.first.click()
        expect(page.get_by_text("系统忙不过来了")).to_have_count(0, timeout=20_000)
    goto(lab, page, "/agents")
    quiet(page)
    button(page, "创建智能体").click()
    box = dialog(page, "创建智能体")
    name = lab.named("出错时提交")
    box.get_by_placeholder("例如：合同审阅助手").fill(name)
    page.route(re.compile(r"/atlas/v1/agents$"), fail)
    button(box, "创建").click()
    expect(page.locator(".ant-message-notice, .ant-alert-error").first).to_be_visible()
    screens.take(page, "新建时出错")
    expect(box).to_be_visible()
    expect(box.get_by_placeholder("例如：合同审阅助手")).to_have_value(name)
    page.unroute(re.compile(r"/atlas/v1/agents$"))
    assert lab.rows("SELECT 1 FROM agent WHERE name = %(n)s", n=name) == []
    assert wrong == [], "\n".join(wrong)
