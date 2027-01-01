from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import pytest
from atlas_itest.browser import (
    PageProblems,
    Screens,
    button,
    choose,
    dialog,
    row,
    row_action,
    search,
    toast,
)
from atlas_itest.kit import until
from conftest import ADMIN, ATLAS, BUILDER, MEMBER, WORKER, Agent, Lab, confirm, goto, new_chat
from playwright.sync_api import Locator, Page, expect

Ui = Callable[[str, str], Page]
Watch = Callable[..., PageProblems]
GW = "/mcp/api/v1"
GW_DB = "atlas_mcpgateway"
HOLDER_DELAY_S = 60


@dataclass
class Tools:
    lab: Lab

    @property
    def url(self) -> str:
        return self.lab.config.tools_url

    @property
    def token(self) -> str:
        return self.lab.config.tools_token

    def name(self) -> str:
        return self.lab.slug()[:24]

    def service(self, name: str, visibility: str = "public", url: str = "") -> str:
        body = {
            "kind": "mcp",
            "connection": {"url": url or f"{self.url}/mcp", "transport": "streamable"},
            "credential": {"type": "bearer", "secret": self.token},
            "descriptor": None,
            "name": name,
            "display_name": self.lab.named("客户系统"),
            "description": "查客户、下单",
            "visibility": visibility,
            "pass_identity": True,
            "selected": [],
        }
        return self.lab.admin.post(f"{GW}/services", body)["name"]


@pytest.fixture
def tools(lab: Lab) -> Tools:
    if not lab.config.tools_url:
        pytest.skip("没有假的外部服务")
    return Tools(lab)


def input_below(box: Locator, label: str) -> Locator:
    title = box.locator("div").get_by_text(label, exact=True).first
    return title.locator("xpath=..").locator("input, textarea").first


def my_key(lab: Lab, who: str) -> dict[str, Any]:
    api = lab.api(who)
    found = api.get(f"{GW}/keys/me")
    if not found:
        api.post(f"{GW}/keys/me")
        found = api.get(f"{GW}/keys/me")
    return found


def allowed(lab: Lab, who: str, service: str, tool: str, args: dict[str, Any]) -> bool:
    body = {"key_id": my_key(lab, who)["id"], "arguments": args}
    api = lab.api(who)
    path = f"{GW}/services/{service}/tools/{tool}/call"
    if api.refusal("POST", path, body)[0] >= 400:
        return False
    return not api.post(path, body).get("error")


def stored(lab: Lab, name: str) -> dict[str, Any]:
    (found,) = lab.rows("SELECT * FROM mcp_service WHERE name = %(n)s", GW_DB, n=name)
    return found


def agent_with(lab: Lab, *names: str, prompt: str = WORKER) -> Agent:
    wanted = {n.split(":")[1] for n in names}
    until(lambda: wanted <= known(lab), 90, 3)
    return lab.agent("用外部工具", prompt, list(names))


def known(lab: Lab) -> set[str]:
    listed = lab.api(BUILDER).get(f"{ATLAS}/mcp/servers")
    return {s["name"] for s in (listed["data"] if isinstance(listed, dict) else listed)}


@pytest.mark.case("MCP-P01")
def test_mcp_p01(lab: Lab, ui: Ui, watch: Watch, screens: Screens, tools: Tools) -> None:
    page = ui(ADMIN, "/mcp")
    watch(page)
    name, shown = tools.name(), lab.named("客户系统")
    button(page, "接入服务").click()
    box = dialog(page, "接入服务")
    input_below(box, "服务标识").fill(name)
    input_below(box, "名称").fill(shown)
    input_below(box, "地址").fill(f"{tools.url}/mcp")
    pick = box.get_by_text("服务的认证信息", exact=True).locator("xpath=..").locator(".ant-select")
    choose(page, pick, "Bearer Token")
    box.locator("input[type='password']").fill(tools.token)
    button(box, "连接并读取工具").click()
    expect(row(box, "query")).to_be_visible(timeout=30_000)
    expect(row(box, "order")).to_be_visible()
    screens.take(page, "发现工具")
    button(box, "接入").click()
    toast(page, "已接入")
    page.wait_for_url(re.compile(f"/mcp/services/{name}"))
    expect(row(page, "query")).to_contain_text("可用")
    screens.take(page, "接入以后")

    my_key(lab, ADMIN)
    page.get_by_role("tab", name="谁能用").click()
    button(page, "授权 Key").click()
    box = dialog(page, "授权 Key")
    choose(page, box.locator(".ant-select").first, ADMIN, typed=ADMIN)
    button(box, "保存").click()
    toast(page, "已授权")
    asked = {"name": f"云帆{lab.mark}"}
    assert allowed(lab, ADMIN, name, "query", asked)
    page.get_by_role("tab", name="工具").click()
    button(row(page, "query"), "试调").click()
    box = dialog(page, "试调")
    choose(page, box.locator(".ant-select").first, ADMIN, typed=ADMIN)
    box.locator("textarea").fill(json.dumps(asked, ensure_ascii=False))
    button(box, "调用").click()
    expect(box.locator("pre")).to_contain_text("C-1024", timeout=30_000)
    screens.take(page, "试调")
    button(box, "关闭").last.click()
    page.get_by_role("tab", name="连接设置").click()
    expect(page.get_by_text(re.compile(f"Bearer Token.*{tools.token[-4:]}"))).to_be_visible()
    assert tools.token not in page.content()
    screens.take(page, "连接设置")
    assert tools.token not in str(lab.admin.get(f"{GW}/services/{name}"))
    kept = stored(lab, name)
    assert kept["status"] == "enabled"
    assert tools.token not in str(kept)
    assert kept["credential_tail"]
    assert tools.token.endswith(kept["credential_tail"].lstrip("…*."))
    made = lab.rows(
        "SELECT name, status FROM mcp_tool WHERE service_uuid = %(s)s ORDER BY name",
        GW_DB,
        s=str(kept["uuid"]),
    )
    assert [(m["name"], m["status"]) for m in made] == [
        ("broken", "active"),
        ("order", "active"),
        ("query", "active"),
    ]
    audits = lab.rows(
        "SELECT action FROM mcp_audit WHERE target LIKE %(n)s ORDER BY id", GW_DB, n=f"%{name}%"
    )
    print("审计：", [a["action"] for a in audits])
    assert audits


@pytest.mark.case("MCP-P02")
def test_mcp_p02(lab: Lab, ui: Ui, watch: Watch, screens: Screens, tools: Tools) -> None:
    name = tools.service(tools.name())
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


def scopes(lab: Lab, service: str, who: str) -> list[str]:
    found = lab.rows(
        "SELECT k.tool_name FROM mcp_key_scope k JOIN mcp_service s ON s.uuid = k.service_uuid"
        " WHERE s.name = %(n)s AND k.key_uuid = %(k)s ORDER BY k.tool_name",
        GW_DB,
        n=service,
        k=my_key(lab, who)["id"],
    )
    return [r["tool_name"] for r in found]


def grants(lab: Lab, service: str, who: str) -> list[dict[str, Any]]:
    listed = lab.admin.get(f"{GW}/services/{service}/grants")["keys"]
    return [g for g in listed if g["key"]["id"] == my_key(lab, who)["id"]]


@pytest.mark.case("MCP-P03")
def test_mcp_p03(lab: Lab, ui: Ui, watch: Watch, screens: Screens, tools: Tools) -> None:
    name = tools.service(tools.name(), "private")
    shown = lab.named("客户系统")
    my_key(lab, MEMBER)
    member = ui(MEMBER, "/mcp")
    watch(member)
    member.get_by_placeholder("搜索服务").fill(name)
    expect(member.get_by_text("没有找到")).to_be_visible()
    assert not allowed(lab, MEMBER, name, "query", {"name": "一"})

    boss = ui(ADMIN, f"/mcp/services/{name}")
    watch(boss)
    boss.get_by_role("tab", name="谁能用").click()
    button(boss, "授权 Key").click()
    box = dialog(boss, "授权 Key")
    choose(boss, box.locator(".ant-select").first, MEMBER, typed=MEMBER)
    box.get_by_text("指定工具").click()
    box.locator(".ant-checkbox-wrapper").filter(has_text="query").click()
    screens.take(boss, "授权")
    button(box, "保存").click()
    toast(boss, "已授权")
    expect(row(boss, MEMBER)).to_be_visible()
    (granted,) = grants(lab, name, MEMBER)
    assert (granted["scope"], granted["tools"]) == ("tools", ["query"])
    assert scopes(lab, name, MEMBER) == ["query"]
    assert allowed(lab, MEMBER, name, "query", {"name": "一"})
    assert not allowed(lab, MEMBER, name, "order", {"customer": "C-1", "count": 1})
    member.reload()
    member.get_by_placeholder("搜索服务").fill(name)
    member.get_by_text(shown).first.click()
    expect(row(member, "query")).to_contain_text("✓ 工具级")
    expect(row(member, "order")).to_contain_text("没有授权")
    screens.take(member, "授权以后")

    row_action(boss, row(boss, MEMBER), "收回")
    confirm(boss, "收回")
    toast(boss, "已收回授权")
    assert not allowed(lab, MEMBER, name, "query", {"name": "一"})
    assert grants(lab, name, MEMBER) == []
    assert scopes(lab, name, MEMBER) == []
    goto(lab, member, "/mcp")
    member.get_by_placeholder("搜索服务").fill(name)
    expect(member.get_by_text("没有找到")).to_be_visible()


@pytest.mark.case("MCP-P04")
def test_mcp_p04(lab: Lab, ui: Ui, watch: Watch, screens: Screens, tools: Tools) -> None:
    good, dead = tools.service(tools.name()), tools.service(tools.name())
    body = {
        "connection": {"url": tools.url.rsplit(":", 1)[0] + ":18999/mcp", "transport": "streamable"}
    }
    prompt = f"{WORKER}工具失败了不要重试，接着做下一步。"
    agent = agent_with(lab, f"mcp:{good}:broken", f"mcp:{dead}:query", prompt=prompt)
    lab.admin.put(f"{GW}/services/{dead}/connection", body)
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
    for inner in ("Traceback", "10.244.", "10.96.", ".svc", ":18999"):
        assert inner not in shown, f"页面上出现了 {inner}"
    (run,) = lab.runs(chat.thread)
    assert run["status"] == "succeeded"
    assert len(lab.events(run["uuid"], "tool.failed")) == 2


@pytest.mark.case("MCP-P05")
def test_mcp_p05(lab: Lab, ui: Ui, watch: Watch, screens: Screens, tools: Tools) -> None:
    page = ui(ADMIN, "/mcp")
    watch(page)
    name = tools.name()
    button(page, "接入服务").click()
    box = dialog(page, "接入服务")
    box.locator(".ant-segmented-item").filter(has_text="接口文档导入").click()
    input_below(box, "服务标识").fill(name)
    input_below(box, "名称").fill(lab.named("订单服务"))
    input_below(box, "Base URL").fill(tools.url)
    box.get_by_placeholder(re.compile("openapi.json")).fill(f"{tools.url}/openapi.json")
    pick = box.get_by_text("服务的认证信息", exact=True).locator("xpath=..").locator(".ant-select")
    choose(page, pick, "Bearer Token")
    box.locator("input[type='password']").fill(tools.token)
    box.locator(".ant-radio-wrapper").filter(has_text="所有人").click()
    button(box, "解析 OpenAPI").click()
    expect(row(box, "GET /orders/{order_id}")).to_be_visible(timeout=30_000)
    expect(row(box, "POST /orders")).to_be_visible()
    screens.take(page, "解析接口")
    button(box, "接入").click()
    toast(page, "已接入")
    page.wait_for_url(re.compile(f"/mcp/services/{name}"))
    kept = stored(lab, name)
    assert (kept["kind"], kept["status"]) == ("rest", "enabled")
    made = lab.rows(
        "SELECT name, mapping FROM mcp_tool WHERE service_uuid = %(s)s",
        GW_DB,
        s=str(kept["uuid"]),
    )
    assert len(made) == 2
    assert all(m["mapping"] for m in made)
    by_method = {m["mapping"]["method"]: m["name"] for m in made}
    tries = {
        "GET": ({"order_id": f"O{lab.mark}", "detail": "全部"}, "已发货"),
        "POST": ({"item": f"椅子{lab.mark}", "count": 2}, "O-2048"),
    }
    for method, (args, back) in tries.items():
        button(row(page, by_method[method]), "试调").click()
        box = dialog(page, "试调")
        box.locator(".ant-select").first.click()
        popup = page.locator(".ant-select-dropdown:not(.ant-select-dropdown-hidden)").last
        popup.locator(".ant-select-item-option").first.click()
        box.locator("textarea").fill(json.dumps(args, ensure_ascii=False))
        button(box, "调用").click()
        expect(box.locator("pre")).to_contain_text(back, timeout=30_000)
        shown = box.locator("pre").inner_text()
        assert all(str(v) in shown for v in args.values()), shown
        screens.take(page, f"试调 {method}")
        button(box, "关闭").last.click()


@pytest.mark.case("MCP-P06")
def test_mcp_p06(lab: Lab, ui: Ui, watch: Watch, screens: Screens, tools: Tools) -> None:
    name = tools.service(tools.name())
    prompt = f"{WORKER}工具用不了的话不要想别的办法，直接回复「完成」。"
    agent = agent_with(lab, f"mcp:{name}:query", prompt=prompt)
    boss = ui(ADMIN, f"/mcp/services/{name}")
    watch(boss)
    boss.on("pageerror", lambda e: print("PAGEERROR", str(e)[:600], flush=True))
    boss.get_by_role("button", name="更多操作").first.click()
    boss.locator(".ant-dropdown:not(.ant-dropdown-hidden)").get_by_text("停用").click()
    asked = boss.locator(".ant-modal-confirm").last
    expect(asked).to_contain_text(agent.name, timeout=15_000)
    screens.take(boss, "停用确认")
    confirm(boss, "停用")
    toast(boss, "已停用")
    expect(boss.locator(".ant-tag").filter(has_text="已停用").first).to_be_visible()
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
    button(boss, "启用").click() if button(boss, "启用").count() else row_enable(boss)
    toast(boss, "已启用")
    until(lambda: stored(lab, name)["status"] == "enabled", 15, 1)
    page.wait_for_timeout(35_000)
    chat.ask(ask, 2)
    second = lab.runs(chat.thread)[-1]
    assert second["status"] == "succeeded"
    assert len(lab.events(second["uuid"], "tool.completed")) == 1
    assert re.search("用不了|不可用|停用|没有.*工具", shown), f"没写明工具用不了：{shown[-300:]}"


def row_enable(page: Page) -> None:
    page.get_by_role("button", name="更多操作").first.click()
    page.locator(".ant-dropdown:not(.ant-dropdown-hidden)").get_by_text("启用").click()


@pytest.mark.case("MCP-P07")
def test_mcp_p07(lab: Lab, ui: Ui, watch: Watch, screens: Screens, tools: Tools) -> None:
    name = tools.service(tools.name())
    prompt = f"{WORKER}工具用不了的话不要想别的办法，直接回复「完成」。"
    agent = agent_with(lab, f"mcp:{name}:query", prompt=prompt)
    worker = str(lab.api(BUILDER).get(f"{ATLAS}/agents/{agent.id}")["digital_employee_uid"])
    (key,) = lab.rows(
        "SELECT status, client_uid::text AS holder FROM mcp_api_key WHERE client_code = %(c)s",
        GW_DB,
        c=agent.id,
    )
    assert key == {"status": "active", "holder": worker}

    boss = ui(ADMIN, "/mcp/agent-keys")
    watch(boss)
    boss.goto(f"{lab.config.base_url}/uc-ui/digital")
    search(boss, "搜索名称、账号", agent.name)
    line = row(boss, agent.name)
    expect(line).to_have_count(1)
    screens.take(boss, "一个智能体一行")
    row_action(boss, line, "停用")
    confirm(boss, "停用")
    expect(line).to_contain_text("已停用")

    goto(lab, boss, "/mcp/agent-keys")
    search(boss, "搜索智能体", agent.name)
    expect(row(boss, agent.name)).to_contain_text("绑定账号已停用")
    screens.take(boss, "Key 跟着失效")
    boss.wait_for_timeout(HOLDER_DELAY_S * 1000)

    chat = new_chat(lab, ui, MEMBER, agent)
    watch(chat.page)
    ask = f"用查询客户的工具查「停用{lab.mark}」，然后只回复「完成」"
    chat.ask(ask)
    screens.take(chat.page, "停用期间")
    first = lab.runs(chat.thread)[-1]
    assert first["status"] == "succeeded"
    assert lab.events(first["uuid"], "tool.completed") == []

    boss.goto(f"{lab.config.base_url}/uc-ui/digital")
    search(boss, "搜索名称、账号", agent.name)
    row_action(boss, line, "启用")
    expect(line).to_contain_text("正常")
    chat.ask(ask, 2)
    second = lab.runs(chat.thread)[-1]
    assert second["status"] == "succeeded"
    assert len(lab.events(second["uuid"], "tool.completed")) == 1
