from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

import pytest
from atlas_itest.browser import (
    PageProblems,
    Screens,
    button,
    dialog,
    row,
    row_action,
    search,
    toast,
)
from atlas_itest.kit import until
from conftest import (
    ADMIN,
    ATLAS,
    BUILDER,
    MCP,
    MEMBER,
    MEMBER_2,
    WORKER,
    Agent,
    Lab,
    Outside,
    confirm,
    goto,
    new_chat,
)
from playwright.sync_api import Locator, Page, expect

Ui = Callable[[str, str], Page]
Watch = Callable[..., PageProblems]
GW_DB = "atlas_mcpgateway"
HOLDER_DELAY_S = 60
SYNC_GAP_S = 11
ANSWERS_S = 180
CONNECT_REFUSED = r"POST .*/mcp/api/v1/services 返回 400"
RENAMED = r"GET .*/descriptions/services/fake-tools 返回 404"
GIVE_UP = f"{WORKER}工具用不了的话不要想别的办法，直接回复「完成」。"


def agent_with(lab: Lab, *names: str, prompt: str = WORKER) -> Agent:
    wanted = {n.split(":")[1] for n in names}
    until(lambda: wanted <= known(lab), 90, 3)
    return lab.agent("用外部工具", prompt, list(names), auto_select=False)


def again(mark: str) -> str:
    return f"工具已经修好了，请重新调用查询客户的工具查「{mark}」，然后只回复「完成」"


def known(lab: Lab) -> set[str]:
    listed = lab.api(BUILDER).get(f"{ATLAS}/mcp/servers")
    return {s["name"] for s in (listed["data"] if isinstance(listed, dict) else listed)}


def stored(lab: Lab, name: str) -> dict[str, Any]:
    (found,) = lab.rows("SELECT * FROM mcp_service WHERE name = %(n)s", GW_DB, n=name)
    return found


def tools_of(lab: Lab, name: str) -> dict[str, dict[str, Any]]:
    found = lab.rows(
        "SELECT * FROM mcp_tool WHERE service_uuid = %(s)s ORDER BY name",
        GW_DB,
        s=str(stored(lab, name)["uuid"]),
    )
    return {one["name"]: one for one in found}


def audited(lab: Lab, name: str) -> set[str]:
    found = lab.rows(
        "SELECT action FROM mcp_audit WHERE target = %(n)s OR target LIKE %(t)s",
        GW_DB,
        n=name,
        t=f"{name}/%",
    )
    return {one["action"] for one in found}


def connect(page: Page, outside: Outside, label: str, path: str) -> None:
    page.get_by_label(label).fill(f"{outside.url}{path}")
    button(page, "连接").click()
    expect(page.get_by_text("地址正确，服务需要访问凭据")).to_be_visible(timeout=30_000)
    page.locator("input[type='password']").fill(outside.token)
    page.locator("main .ant-btn-primary").click()


def name_it(page: Page, lab: Lab, title: str) -> tuple[str, str]:
    name, shown = lab.slug()[:24], lab.named(title)
    page.get_by_label("服务名称").fill(shown)
    page.get_by_label("服务标识").fill(name)
    return name, shown


def try_out(page: Page, tool: str, values: dict[str, str]) -> Locator:
    row(page, tool).get_by_text("试用", exact=True).click()
    box = dialog(page, "试用")
    for label, value in values.items():
        box.get_by_label(label, exact=True).fill(value)
    button(box, "执行").click()
    expect(box.get_by_text(re.compile(r"成功，\d+\.\d 秒"))).to_be_visible(timeout=30_000)
    return box


def enable_for_everyone(page: Page) -> None:
    button(page, "下一步").click()
    page.get_by_role("radio", name=re.compile("全企业")).click()
    expect(page.get_by_text("启用后，全企业可以使用")).to_be_visible()


@pytest.mark.case("MCP-P01")
def test_mcp_p01(lab: Lab, ui: Ui, watch: Watch, screens: Screens, outside: Outside) -> None:
    page = ui(ADMIN, "/mcp")
    watch(page, CONNECT_REFUSED, RENAMED)
    button(page, "接入服务").click()
    connect(page, outside, "服务地址", "/mcp")
    expect(page.get_by_text("连接成功，读取到 3 个工具")).to_be_visible(timeout=30_000)
    for tool in ("query", "order", "broken"):
        expect(row(page, tool).get_by_role("switch")).to_be_checked()
    name, shown = name_it(page, lab, "客户系统")
    screens.take(page, "读取到工具")
    asked = f"云帆{lab.mark}"
    box = try_out(page, "query", {"客户名称": asked})
    expect(box).to_contain_text("C-1024")
    expect(box).to_contain_text(asked)
    screens.take(page, "试用")
    button(box, "关闭").last.click()

    member = ui(MEMBER, "/mcp")
    watch(member)
    search(member, "搜索服务", shown)
    expect(member.get_by_text("没有找到")).to_be_visible()
    enable_for_everyone(page)
    screens.take(page, "可用范围")
    button(page, "启用").click()
    expect(page.get_by_text(f"{shown} 已启用")).to_be_visible()
    screens.take(page, "已启用")
    member.reload()
    search(member, "搜索服务", shown)
    expect(row(member, shown)).to_contain_text("全部智能体")
    expect(button(member, "接入服务")).to_have_count(0)
    screens.take(member, "成员看到的")

    goto(lab, page, f"/mcp/services/{name}?tab=connection")
    expect(page.get_by_text(re.compile(re.escape(outside.token[-4:])))).to_be_visible()
    assert outside.token not in page.content()
    screens.take(page, "连接")
    service = f"{MCP}/services/{name}"
    assert outside.token not in str(lab.admin.get(service))
    seen = lab.api(MEMBER).get(service)
    assert seen["manage"] is None
    assert outside.url not in str(seen)
    kept = stored(lab, name)
    assert (kept["status"], kept["visibility"]) == ("enabled", "public")
    assert outside.token not in str(kept)
    assert outside.token.endswith(kept["credential_tail"])
    made = tools_of(lab, name)
    assert {n: t["status"] for n, t in made.items()} == {
        "broken": "active",
        "order": "active",
        "query": "active",
    }
    assert {"service.update", "service.enable"} <= audited(lab, name)


@pytest.mark.case("MCP-P02")
def test_mcp_p02(lab: Lab, ui: Ui, watch: Watch, screens: Screens, outside: Outside) -> None:
    name = outside.service("客户系统")
    agent = agent_with(lab, f"mcp:{name}:query")
    chat = new_chat(lab, ui, MEMBER, agent)
    page, customer = chat.page, f"云帆{lab.mark}"
    watch(page)
    chat.ask(f"用查询客户的工具查「{customer}」，然后只回复它返回的客户编号")
    expect(chat.answers.last).to_contain_text("C-1024")
    line = chat.open_steps().first
    expect(line).to_contain_text("query")
    line.click()
    screens.take(page, "调用外部工具")
    shown = page.locator("body").inner_text()
    assert customer in shown
    assert f"客户「{customer}」的编号是 C-1024" in shown
    (run,) = lab.runs(chat.thread)
    assert run["status"] == "succeeded"
    (done,) = lab.events(run["uuid"], "tool.completed")
    assert customer in str(done["data"]), "假服务收到的名称不对"


def key_of(lab: Lab, who: str) -> tuple[str, str]:
    api = lab.api(who)
    made = api.post(f"{MCP}/keys/{'me/reset' if api.get(f'{MCP}/keys/me') else 'me'}")
    return made["id"], made["secret"]


def scopes(lab: Lab, service: str, key: str) -> list[str]:
    found = lab.rows(
        "SELECT k.tool_name FROM mcp_key_scope k JOIN mcp_service s ON s.uuid = k.service_uuid"
        " WHERE s.name = %(n)s AND k.key_uuid = %(k)s ORDER BY k.tool_name",
        GW_DB,
        n=service,
        k=key,
    )
    return [r["tool_name"] for r in found]


@pytest.mark.case("MCP-P03")
def test_mcp_p03(lab: Lab, ui: Ui, watch: Watch, screens: Screens, outside: Outside) -> None:
    helper = lab.agent("能用的")
    name = outside.service("客户系统", members=(outside.agent(helper),))
    key, secret = key_of(lab, MEMBER_2)
    asked, order = {"name": "一"}, {"customer": "C-1", "count": 1}
    member = ui(MEMBER_2, f"/mcp/services/{name}")
    watch(member)
    expect(row(member, "query")).to_be_visible()
    expect(member.get_by_text(re.compile("没有授权。需要使用时，请联系"))).to_be_visible()
    screens.take(member, "没有授权")
    assert not outside.called(name, "query", secret, asked)

    boss = ui(ADMIN, f"/mcp/services/{name}?tab=scope")
    watch(boss)
    button(boss, "添加").nth(1).click()
    box = dialog(boss, "添加成员")
    box.get_by_placeholder("搜索姓名或账号").fill(MEMBER_2)
    box.get_by_role("checkbox", name=re.compile(MEMBER_2)).check()
    button(box, "添加 1 个").click()
    line = boss.locator("li").filter(has_text=MEMBER_2)
    expect(line).to_contain_text("全部工具")
    line.get_by_text("全部工具").click()
    box = dialog(boss, f"{MEMBER_2} 可以使用的工具")
    box.get_by_role("radio", name=re.compile("指定的工具")).check()
    for tool, wanted in (("query", True), ("broken", False)):
        box.get_by_role("checkbox", name=re.compile(f"^{tool}")).set_checked(wanted)
    screens.take(boss, "指定的工具")
    box.locator(".ant-modal-footer .ant-btn-primary").click()
    expect(line).to_contain_text("1 个工具")
    assert scopes(lab, name, key) == ["query"]
    assert outside.called(name, "query", secret, asked)
    assert not outside.called(name, "order", secret, order)
    screens.take(boss, "可用范围")

    line.get_by_role("button", name=f"移除 {MEMBER_2}").click()
    confirm(boss, "移除")
    expect(line).to_have_count(0)
    assert not outside.called(name, "query", secret, asked)
    assert scopes(lab, name, key) == []


@pytest.mark.case("MCP-P04")
def test_mcp_p04(lab: Lab, ui: Ui, watch: Watch, screens: Screens, outside: Outside) -> None:
    box = lab.slug()
    good, dead = outside.service("客户系统"), outside.service("断开的系统", f"/box/{box}/mcp")
    prompt = f"{WORKER}工具失败了不要重试，接着做下一步。"
    agent = agent_with(lab, f"mcp:{good}:broken", f"mcp:{dead}:query", prompt=prompt)
    outside.change(box, down=True)
    chat = new_chat(lab, ui, MEMBER, agent)
    page = chat.page
    watch(page)
    chat.ask(
        "先调用一次 broken 工具，再用查询客户的工具查一次「云帆」，"
        "两个都试过以后，只回复「都没成功」"
    )
    expect(chat.answers.last).to_contain_text("没成功")
    steps = chat.open_steps()
    for step in steps.all():
        step.click()
    screens.take(page, "两次都失败")
    shown = page.locator("body").inner_text()
    assert "库存系统正在盘点" in shown
    for inner in ("Traceback", "10.244.", "10.96.", ".svc", f"/box/{box}"):
        assert inner not in shown, f"页面上出现了 {inner}"
    (run,) = lab.runs(chat.thread)
    assert run["status"] == "succeeded"
    assert len(lab.events(run["uuid"], "tool.failed")) == 2


@pytest.mark.case("MCP-P05")
def test_mcp_p05(lab: Lab, ui: Ui, watch: Watch, screens: Screens, outside: Outside) -> None:
    page = ui(ADMIN, "/mcp/connect")
    watch(page, CONNECT_REFUSED)
    page.get_by_role("radio", name=re.compile("HTTP 接口")).check()
    connect(page, outside, "接口文档地址", "/openapi.json")
    expect(page.get_by_text("连接成功，读取到 2 个工具")).to_be_visible(timeout=30_000)
    name, shown = name_it(page, lab, "订单服务")
    reading, writing = row(page, "查一个订单"), row(page, "新建订单")
    expect(reading).to_contain_text("只读")
    expect(writing).to_contain_text("会修改数据")
    screens.take(page, "读取到接口")
    order, item = f"O{lab.mark}", f"椅子{lab.mark}"
    box = try_out(page, "查一个订单", {"order_id": order, "detail": "全部"})
    for said in ("已发货", order, "全部"):
        expect(box).to_contain_text(said)
    screens.take(page, "试用查订单")
    button(box, "关闭").last.click()
    box = try_out(page, "新建订单", {"item": item, "count": "2"})
    for said in ("会真实修改数据", "O-2048", item):
        expect(box).to_contain_text(said)
    screens.take(page, "试用新建订单")
    button(box, "关闭").last.click()
    enable_for_everyone(page)
    expect(page.get_by_text("启用的工具里有 1 个会修改或删除数据")).to_be_visible()
    button(page, "启用").click()
    expect(page.get_by_text(f"{shown} 已启用")).to_be_visible()
    kept = stored(lab, name)
    assert (kept["kind"], kept["status"]) == ("rest", "enabled")
    made = tools_of(lab, name)
    assert len(made) == 2
    assert all(m["mapping"] for m in made.values())


@pytest.mark.case("MCP-P06")
def test_mcp_p06(lab: Lab, ui: Ui, watch: Watch, screens: Screens, outside: Outside) -> None:
    name = outside.service("客户系统")
    agent = agent_with(lab, f"mcp:{name}:query", prompt=GIVE_UP)
    boss = ui(ADMIN, f"/mcp/services/{name}")
    watch(boss)
    button(boss, "停用").click()
    expect(boss.locator(".ant-modal-confirm").last).to_contain_text("停用后，全企业都不能使用")
    screens.take(boss, "停用确认")
    confirm(boss, "停用")
    toast(boss, "已停用")
    expect(boss.get_by_text("已停用，智能体和成员都不能使用")).to_be_visible()
    assert stored(lab, name)["status"] == "disabled"
    chat = new_chat(lab, ui, MEMBER, agent)
    page = chat.page
    watch(page)
    ask = f"用查询客户的工具查「停用{lab.mark}」，然后只回复「完成」"
    chat.ask(ask)
    screens.take(page, "停用期间")
    first = lab.runs(chat.thread)[-1]
    assert first["status"] == "succeeded"
    assert lab.events(first["uuid"], "tool.completed") == []
    shown = page.locator("[class*='pane']").last.inner_text()
    button(boss, "启用").click()
    toast(boss, "已启用")
    until(lambda: stored(lab, name)["status"] == "enabled", 15, 1)
    page.wait_for_timeout(35_000)
    chat.ask(again(lab.mark), 2)
    second = lab.runs(chat.thread)[-1]
    assert second["status"] == "succeeded"
    assert len(lab.events(second["uuid"], "tool.completed")) == 1
    assert re.search("用不了|不可用|停用|没有.*工具", shown), f"没写明工具用不了：{shown[-300:]}"


@pytest.mark.case("MCP-P07")
def test_mcp_p07(lab: Lab, ui: Ui, watch: Watch, screens: Screens, outside: Outside) -> None:
    name = outside.service("客户系统")
    agent = agent_with(lab, f"mcp:{name}:query", prompt=GIVE_UP)
    worker = str(lab.api(BUILDER).get(f"{ATLAS}/agents/{agent.id}")["digital_employee_uid"])
    (key,) = lab.rows(
        "SELECT status, client_uid::text AS holder FROM mcp_api_key WHERE client_code = %(c)s",
        GW_DB,
        c=agent.id,
    )
    assert key == {"status": "active", "holder": worker}

    boss = ui(ADMIN, "/mcp")
    watch(boss)
    boss.goto(f"{lab.config.base_url}/uc-ui/digital")
    search(boss, "搜索名称、账号", agent.name)
    line = row(boss, agent.name)
    expect(line).to_have_count(1)
    screens.take(boss, "一个智能体一行")
    row_action(boss, line, "停用")
    confirm(boss, "停用")
    expect(line).to_contain_text("已停用")
    boss.wait_for_timeout(HOLDER_DELAY_S * 1000)

    chat = new_chat(lab, ui, MEMBER, agent)
    watch(chat.page)
    ask = f"用查询客户的工具查「停用{lab.mark}」，然后只回复「完成」"
    chat.ask(ask)
    screens.take(chat.page, "停用期间")
    first = lab.runs(chat.thread)[-1]
    assert first["status"] == "succeeded"
    assert lab.events(first["uuid"], "tool.completed") == []

    row_action(boss, line, "启用")
    expect(line).to_contain_text("正常")
    chat.ask(again(lab.mark), 2)
    second = lab.runs(chat.thread)[-1]
    assert second["status"] == "succeeded"
    assert len(lab.events(second["uuid"], "tool.completed")) == 1


@pytest.mark.case("MCP-P08")
def test_mcp_p08(lab: Lab, ui: Ui, watch: Watch, screens: Screens, outside: Outside) -> None:
    box, renewed = lab.slug(), f"demo_{lab.mark}_new1"
    name = outside.service("客户系统", f"/box/{box}/mcp")
    shown = lab.named("客户系统")
    agent = agent_with(lab, f"mcp:{name}:query", prompt=GIVE_UP)
    outside.only(name, outside.agent(agent))
    outside.change(box, token=renewed)
    chat = new_chat(lab, ui, MEMBER, agent)
    watch(chat.page)
    ask = f"用查询客户的工具查「云帆{lab.mark}」，然后只回复「完成」"
    chat.ask(ask)
    screens.take(chat.page, "凭据失效期间")
    first = lab.runs(chat.thread)[-1]
    assert first["status"] == "succeeded"
    assert lab.events(first["uuid"], "tool.completed") == []

    boss = ui(ADMIN, "/mcp")
    watch(boss, r"PUT .*/credential 返回 400")
    search(boss, "搜索服务", shown)
    line = row(boss, shown)
    expect(line).to_contain_text("连接失败")
    expect(line).to_contain_text("凭据不正确")
    screens.take(boss, "连接失败")
    broken = stored(lab, name)
    assert broken["failure_kind"] == "credential_rejected"
    assert broken["failing_since"] is not None
    button(line, "修复").click()
    notice = boss.get_by_role("alert").filter(has_text="开始不能使用")
    expect(notice).to_contain_text(agent.name)
    screens.take(boss, "影响哪些智能体")
    button(notice, "更换凭据").click()
    swap = dialog(boss, "更换凭据")
    secret = swap.locator("input[type='password']")
    secret.fill("demo_wrong_token")
    save = swap.locator(".ant-modal-footer .ant-btn-primary")
    expect(save).to_have_text("验证并更换")
    save.click()
    expect(swap.get_by_text(re.compile("凭据不正确"))).to_be_visible(timeout=30_000)
    screens.take(boss, "新凭据不对")
    assert outside.token.endswith(stored(lab, name)["credential_tail"])
    secret.fill(renewed)
    save.click()
    toast(boss, "凭据有效，服务已恢复")
    expect(boss.locator(".ant-tag").filter(has_text="已启用").first).to_be_visible()
    fixed = stored(lab, name)
    assert (fixed["failure_kind"], fixed["failing_since"]) == (None, None)
    assert renewed.endswith(fixed["credential_tail"])
    chat.ask(again(lab.mark), 2)
    second = lab.runs(chat.thread)[-1]
    assert second["status"] == "succeeded"
    assert len(lab.events(second["uuid"], "tool.completed")) == 1


def tool(name: str, about: str, *params: str, **marks: bool) -> dict[str, Any]:
    properties = {p: {"type": "string", "description": p} for p in params}
    schema = {"type": "object", "properties": properties, "required": list(params[:1])}
    return {"name": name, "description": about, "inputSchema": schema, "annotations": marks}


CHANGED = [
    tool("query", "按名称查询客户，返回客户编号", "name", "region", readOnlyHint=True),
    tool("order", "给客户下单，没有付款的旧订单会被删除", "customer", destructiveHint=True),
    tool("stock", "查询一种商品还有多少库存", "item", readOnlyHint=True),
    tool("delete_customer", "删除客户，删除以后不能恢复", "customer", destructiveHint=True),
]


@pytest.mark.case("MCP-P09")
def test_mcp_p09(lab: Lab, ui: Ui, watch: Watch, screens: Screens, outside: Outside) -> None:
    box = lab.slug()
    name = outside.service("客户系统", f"/box/{box}/mcp")
    outside.change(box, tools=CHANGED)
    page = ui(ADMIN, f"/mcp/services/{name}")
    watch(page)
    expect(row(page, "broken")).to_be_visible()
    page.wait_for_timeout(SYNC_GAP_S * 1000)
    button(page, "同步").click()
    toast(page, "已同步")
    notice = page.get_by_role("status").filter(has_text="已自动停用")
    for said in (
        "1 个工具变成会删除数据，已自动停用",
        "新增 2 个工具，1 个没有启用",
        "1 个工具有变化",
        "服务去掉了 1 个工具",
    ):
        expect(notice).to_contain_text(said)
    screens.take(page, "工具有变化")
    expect(row(page, "order")).to_contain_text("已自动停用")
    expect(row(page, "broken")).to_have_count(0)
    on = {"query": True, "stock": True, "order": False, "delete_customer": False}
    for one, active in on.items():
        expect(page.get_by_role("switch", name=f"启用 {one}")).to_be_checked(checked=active)
    button(notice, "知道了").click()
    expect(notice).to_have_count(0)
    expect(
        page.locator(".ant-table .ant-tag").filter(has_text=re.compile("新增|有变化"))
    ).to_have_count(0)
    page.get_by_role("switch", name="启用 order").click()
    expect(page.locator(".ant-modal-confirm").last).to_contain_text("会删除数据")
    screens.take(page, "再启用会删除数据的")
    confirm(page, "启用")
    toast(page, "已启用 1 个工具")
    expect(page.get_by_role("switch", name="启用 order")).to_be_checked()
    made = tools_of(lab, name)
    assert made["broken"]["removed_at"] is not None
    gone = made["delete_customer"]
    assert (gone["effect"], gone["status"]) == ("destructive", "disabled")
    assert "tool.enable" in audited(lab, name)


ASKING_FOR_DELETED = r"POST .*/descriptions/services/.* 返回 404"


@pytest.mark.case("MCP-P10")
def test_mcp_p10(lab: Lab, ui: Ui, watch: Watch, screens: Screens, outside: Outside) -> None:
    helper = lab.agent("能用的", owner=ADMIN)
    first, second = outside.draft("没接完的"), outside.draft("不要了的")
    outside.let(first["name"], outside.agent(helper))
    other = lab.person("MCP 管理员", {"atlas": "ATLAS_MEMBER", "mcp-gateway": "MCP_ADMIN"})
    page = ui(other, "/mcp")
    watch(page, ASKING_FOR_DELETED)
    search(page, "搜索服务", lab.mark)
    for one in (first, second):
        expect(row(page, one["display_name"])).to_contain_text("草稿")
    screens.take(page, "两份草稿")
    button(row(page, first["display_name"]), "继续").click()
    expect(page.get_by_text(helper.name)).to_be_visible()
    screens.take(page, "接着选可用范围")
    button(page, "启用").click()
    expect(page.get_by_text(f"{first['display_name']} 已启用")).to_be_visible()
    goto(lab, page, f"/mcp/connect/{second['name']}")
    page.get_by_text("删除草稿", exact=True).click()
    confirm(page, "删除")
    toast(page, "已删除草稿")
    search(page, "搜索服务", lab.mark)
    expect(row(page, first["display_name"])).to_contain_text("已启用")
    expect(row(page, second["display_name"])).to_have_count(0)
    kept = stored(lab, first["name"])
    assert (kept["status"], kept["created_by"]) == ("enabled", lab[ADMIN].id)
    owners = lab.admin.get(f"{MCP}/services/{first['name']}/scope")["owners"]
    assert {one["user_id"] for one in owners} == {lab[ADMIN].id, lab[other].id}
    gone = "SELECT 1 FROM mcp_service WHERE name = %(n)s"
    assert lab.rows(gone, GW_DB, n=second["name"]) == []


TESTED = re.compile(r"\d+ 个测试问题，")


@pytest.mark.case("MCP-P11")
def test_mcp_p11(lab: Lab, ui: Ui, watch: Watch, screens: Screens, outside: Outside) -> None:
    name = outside.service("客户系统")
    page = ui(ADMIN, f"/mcp/services/{name}")
    watch(page)
    line = row(page, "query")
    line.click()
    box = dialog(page, "query")
    expect(box.get_by_text(TESTED).first).to_be_visible(timeout=ANSWERS_S * 1000)
    screens.take(page, "描述测试完")
    box.get_by_text("查看测试问题").click()
    questions = dialog(page, "测试问题 · query")
    expect(questions.locator("tbody tr.ant-table-row").first).to_be_visible()
    screens.take(page, "测试问题")
    questions.locator(".ant-modal-footer").get_by_role("button").first.click()
    scene = f"用户给出客户名称，要查客户编号时使用{lab.mark}"
    box.get_by_text("自己修改").click()
    box.get_by_label("描述").fill(scene)
    button(box, "保存并测试").click()
    expect(box.get_by_text(scene).first).to_be_visible()
    until(lambda: len(description_tests(lab, f"{name}/query")) == 2, 30, 1)
    until(
        lambda: {t["state"] for t in description_tests(lab, f"{name}/query")} == {"done"},
        ANSWERS_S,
        3,
    )
    expect(box.get_by_text(TESTED).first).to_be_visible()
    screens.take(page, "改完重新测试")
    listed = lab.admin.get(f"{MCP}/services/{name}")["tools"]
    (found,) = [t for t in listed if t["name"] == "query"]
    assert (found["scene"], found["description"]) == (scene, "按名称查询客户，返回客户编号")


def description_tests(lab: Lab, target: str) -> list[dict[str, Any]]:
    return lab.rows(
        "SELECT t.state FROM description_test t JOIN description_subject s"
        " ON s.subject_uuid = t.subject_uuid WHERE s.target = %(t)s",
        t=target,
    )
