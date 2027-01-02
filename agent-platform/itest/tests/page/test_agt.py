from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

import pytest
from atlas_itest.browser import PageProblems, Screens, button, choose, dialog, menu_item, toast
from atlas_itest.kit import until
from conftest import (
    ADMIN,
    ATLAS,
    BUILDER,
    MEMBER,
    PLAIN,
    Catalog,
    Chat,
    Lab,
    confirm,
    goto,
    history_item,
    new_chat,
)
from playwright.sync_api import Locator, Page, expect

Ui = Callable[[str, str], Page]
Watch = Callable[..., PageProblems]
UC_DB = "atlas_usercenter"


def one(lab: Lab, agent: str) -> dict[str, Any]:
    (found,) = lab.rows(
        "SELECT a.*, a.created_by_uuid::text AS creator, a.digital_employee_uid::text AS worker,"
        " a.draft_updated_by_uuid::text AS editor FROM agent a WHERE agent_uuid = %(a)s",
        a=agent,
    )
    return found


def versions(lab: Lab, agent: str) -> list[dict[str, Any]]:
    return lab.rows(
        "SELECT version, note, kind, agent_version_uuid::text AS uuid FROM agent_version"
        " WHERE agent_uuid = %(a)s AND kind = 'release' ORDER BY version",
        a=agent,
    )


def prompt_box(page: Page) -> Locator:
    return page.get_by_placeholder(re.compile("^告诉它扮演什么角色"))


def saved(page: Page) -> None:
    expect(page.get_by_text("有未发布的修改 · 已自动保存")).to_be_visible(timeout=20_000)


def publish(page: Page, note: str) -> None:
    button(page, "发布").click()
    box = dialog(page, re.compile("发布"))
    box.get_by_placeholder(re.compile("^例如：开启了记忆")).fill(note)
    button(box, "发布").click()
    toast(page, re.compile(r"已发布 v\d+"))


def switch_of(page: Page, title: str) -> Locator:
    return page.locator("[class*='cap']").filter(has_text=title).get_by_role("switch").first


def editor_menu(page: Page) -> Locator:
    back = page.get_by_role("button", name="返回", exact=True)
    return page.locator("header").filter(has=back).get_by_role("button", name="更多", exact=True)


def card(page: Page, name: str) -> Locator:
    return page.locator("[class*='card'], [class*='Card']").filter(has_text=name).last


@pytest.mark.case("AGT-P01")
def test_agt_p01(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    page = ui(BUILDER, "/agents")
    watch(page)
    api = lab.api(BUILDER)
    name = lab.named("合同审阅助手")
    page.get_by_role("button", name="创建智能体").first.click()
    box = dialog(page, "创建智能体")
    box.get_by_placeholder("例如：合同审阅助手").fill(name)
    button(box, "创建").click()
    page.wait_for_url(re.compile(r"/agents/[0-9a-f-]{36}"))
    each = page.url.rstrip("/").rsplit("/", 1)[-1]
    expect(page.locator("header").get_by_text("草稿")).to_be_visible()

    prompt = "不管用户说什么，都只回复：我是合同审阅助手"
    prompt_box(page).fill(prompt)
    model = page.locator(".ant-select").filter(has=page.locator("[role='combobox']")).first
    choose(page, model, lab.model_title())
    tools = {t["name"]: t for t in api.get(f"{ATLAS}/tools")["data"]}
    wanted = [n for n in ("bash", "write_file", "read_file") if n in tools]
    assert "bash" in wanted, sorted(tools)
    for tool in wanted:
        control = switch_of(page, tools[tool]["display_name"] or tool)
        if control.get_attribute("aria-checked") == "false":
            control.click()
    saved(page)
    screens.take(page, "填好配置")

    preview = page.get_by_label("调试预览")
    preview.get_by_label("消息输入框").fill("你是谁？")
    preview.get_by_role("button", name="发送", exact=True).click()
    answer = preview.locator("[class*='prose']:not([class*='proseAside'])")
    expect(answer.last).to_contain_text("我是合同审阅助手", timeout=180_000)
    screens.take(page, "调试预览")
    tried = lab.rows(
        "SELECT thread_uuid::text AS uuid, status FROM thread WHERE agent_uuid = %(a)s", a=each
    )
    assert [t["status"] for t in tried] == ["preview"]
    expect(history_item(page, tried[0]["uuid"])).to_have_count(0)

    note = f"第一次发布 {lab.mark}"
    publish(page, note)
    expect(page.locator("header").get_by_text(re.compile("已发布 v"))).to_be_visible()
    goto(lab, page, "/agents")
    page.get_by_placeholder("搜索智能体").fill(name)
    expect(card(page, name)).to_be_visible()
    screens.take(page, "列表里")
    goto(lab, page, f"/?agent={each}")
    expect(page.get_by_role("button", name="选择智能体")).to_contain_text(name)

    found = api.get(f"{ATLAS}/agents/{each}")
    assert found["status"] == "enabled"
    assert found["spec"]["system_prompt"] == prompt
    assert set(wanted) <= set(found["spec"]["tool_names"])
    listed = api.get(f"{ATLAS}/agents/{each}/versions")["data"]
    print("版本记录：", [(v["version"], v["note"]) for v in listed])
    assert note in [v["note"] for v in listed]
    kept = one(lab, each)
    assert (kept["status"], kept["creator"]) == ("enabled", lab[BUILDER].id)
    assert kept["draft_spec"] is None
    assert note in [v["note"] for v in versions(lab, each)]
    (owner,) = lab.shared(each, BUILDER)
    print("作者自己的级别：", owner["level"])


@pytest.mark.case("AGT-P02")
def test_agt_p02(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    agent = lab.agent("两人同改", readers=())
    api = lab.api(BUILDER)
    subject = {"type": "user", "id": lab[ADMIN].id}
    api.post(f"{ATLAS}/agents/{agent.id}/grants", {"level": "WRITE", "subjects": [subject]})
    first = ui(BUILDER, f"/agents/{agent.id}")
    second = ui(ADMIN, f"/agents/{agent.id}")
    watch(first, "/draft 返回 409")
    watch(second, "/draft 返回 409")
    expect(prompt_box(second)).to_be_visible()
    expect(first.get_by_text(re.compile("也在编辑"))).to_be_visible(timeout=45_000)
    expect(second.get_by_text(re.compile("也在编辑"))).to_be_visible(timeout=45_000)
    screens.take(first, "提示也在编辑")
    before = one(lab, agent.id)["draft_rev"]

    theirs, mine = f"构建者写的 {lab.mark}", f"管理员写的 {lab.mark}"
    prompt_box(first).fill(theirs)
    saved(first)
    prompt_box(second).fill(mine)
    warned = second.locator(".ant-modal-confirm").filter(has_text="别人刚改过这个智能体")
    expect(warned).to_be_visible(timeout=20_000)
    screens.take(second, "提示冲突")
    kept = one(lab, agent.id)
    assert kept["editor"] == lab[BUILDER].id
    assert kept["draft_rev"] == before + 1
    stale = {**lab.spec(mine, []), "approval": {"default_mode": "auto", "allowed_modes": ["auto"]}}
    path = f"{ATLAS}/agents/{agent.id}/draft"
    status, code = lab.admin.refusal("PUT", path, {"spec": stale, "rev": before})
    assert (status, code) == (409, "DRAFT_CONFLICT")
    expect(warned).to_contain_text("两边都改了")
    button(warned, "保留我的修改").click()
    expect(prompt_box(second)).to_have_value(mine)
    until(lambda: one(lab, agent.id)["editor"] == lab[ADMIN].id, 20, 1)
    screens.take(second, "保留自己的修改以后")

    prompt_box(first).fill(f"{theirs}，第二次")
    again = first.locator(".ant-modal-confirm").filter(has_text="别人刚改过这个智能体")
    expect(again).to_be_visible(timeout=20_000)
    button(again, "载入最新，不要我的").click()
    expect(prompt_box(first)).to_have_value(mine)
    screens.take(first, "载入最新以后")


@pytest.mark.case("AGT-P03")
def test_agt_p03(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    old = f"{PLAIN}（旧版 {lab.mark}）"
    agent = lab.agent("换版本", old, readers=())
    chat = new_chat(lab, ui, BUILDER, agent)
    page = chat.page
    watch(page)
    chat.ask("请只回复：收到")
    thread = chat.thread
    goto(lab, page, f"/agents/{agent.id}")
    expect(prompt_box(page)).to_have_value(old)
    prompt_box(page).fill("你是新版助手。不管用户说什么，都只回复：我是新版助手")
    saved(page)
    publish(page, "换成新版")
    goto(lab, page, f"/chat/{thread}")
    said = chat.ask("你是谁？", count=2)
    screens.take(page, "旧会话里用新配置")
    assert "新版助手" in said, said

    goto(lab, page, f"/agents/{agent.id}")
    page.get_by_title("历史版本").click()
    drawer = page.locator(".ant-drawer-open")
    expect(drawer.get_by_text("v1", exact=True)).to_be_visible()
    screens.take(page, "历史版本")
    button(drawer, "恢复").first.click()
    ask = page.locator(".ant-modal-confirm")
    if ask.count():
        button(ask.last, "恢复").click()
    expect(prompt_box(page)).to_have_value(old, timeout=15_000)
    close = page.locator(".ant-drawer-open .ant-drawer-close")
    if close.count():
        close.click()
    publish(page, "恢复第一版")
    first = lab.api(BUILDER).get(f"{ATLAS}/agents/{agent.id}/versions/1")
    assert first["spec"]["system_prompt"] == old
    made = versions(lab, agent.id)
    assert [v["version"] for v in made] == [1, 2, 3]
    used = [str(r["agent_version_uuid"]) for r in lab.runs(thread)]
    assert used == [made[0]["uuid"], made[1]["uuid"]]


@pytest.mark.case("AGT-P04")
def test_agt_p04(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    agent = lab.agent("共享收回", readers=())
    owner = ui(BUILDER, f"/agents/{agent.id}")
    watch(owner)
    button(owner, "共享").click()
    box = owner.locator(".ant-modal, .ant-drawer-open").filter(has_text="添加共享").last
    box.locator(".ant-radio-wrapper").filter(has_text=re.compile("^使用$")).click()
    choose(owner, box.locator(".ant-select").last, MEMBER, typed=MEMBER)
    owner.keyboard.press("Escape")
    box = owner.locator(".ant-modal, .ant-drawer-open").filter(has_text="添加共享").last
    box.locator("button.ant-btn-primary").last.click()
    toast(owner, "已共享")
    line = box.locator("tbody tr").filter(has_text=MEMBER)
    expect(line).to_be_visible()
    screens.take(owner, "名单里出现")
    (granted,) = lab.shared(agent.id, MEMBER)
    assert lab[BUILDER].account in granted["operators"], granted

    page = ui(MEMBER, "/agents")
    watch(page, r"/agents/[0-9a-f-]+", "/threads", "/runs", r"/models\?agent_id=\S+ 返回 404")
    page.get_by_text("共享给我的").click()
    page.get_by_placeholder("搜索智能体").fill(agent.name)
    mine = card(page, agent.name)
    expect(mine).to_be_visible()
    screens.take(page, "成员看到的卡片")
    offered = mine.get_by_role("button").all_inner_texts()
    assert not {"编辑", "归档"} & set(offered), offered
    expect(mine.get_by_role("button", name="更多操作")).to_have_count(0)
    goto(lab, page, f"/?agent={agent.id}")
    chat = Chat(page)
    chat.ask("请只回复：收到")
    thread = chat.thread
    member = lab.api(MEMBER)
    body = {"spec": lab.spec("改", []), "rev": 0}
    status, _ = member.refusal("PUT", f"{ATLAS}/agents/{agent.id}/draft", body)
    assert status in (403, 404)

    line.get_by_role("button", name=re.compile(r"移\s*除")).click()
    toast(owner, "已移除")
    assert lab.shared(agent.id, MEMBER) == []
    body = {"agent_id": agent.id}
    waited = until(lambda: member.refusal("POST", f"{ATLAS}/threads", body)[0] in (403, 404), 60, 2)
    print(f"收回以后 {waited:.0f} 秒不能再新建会话")
    page.reload()
    chat.send("还能用吗？")
    refused = page.locator(".ant-message-notice, .ant-alert, [class*='error'], [class*='fail']")
    expect(refused.filter(has_text=re.compile("权限|不能|不存在")).first).to_be_visible(
        timeout=30_000
    )
    screens.take(page, "收回以后再发")
    goto(lab, page, "/agents")
    page.get_by_placeholder("搜索智能体").fill(agent.name)
    expect(page.get_by_text("没有找到，换个关键词试试")).to_be_visible()
    runs = lab.runs(thread)
    assert [r["status"] for r in runs] == ["succeeded"]
    assert str(runs[0]["created_by_uuid"]) == lab[MEMBER].id


@pytest.mark.case("AGT-P05")
def test_agt_p05(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    agent = lab.agent("要归档的", readers=())
    thread = lab.chatted(BUILDER, agent, "请只回复：收到")
    page = ui(BUILDER, f"/agents/{agent.id}")
    watch(page, "/runs 返回 4", "/threads 返回 4")
    editor_menu(page).click()
    menu_item(page, "归档").click()
    confirm(page, "归档")
    toast(page, "已归档")
    page.wait_for_url(re.compile(r"/agents/?$"))
    page.get_by_placeholder("搜索智能体").fill(agent.name)
    expect(page.get_by_text("没有找到，换个关键词试试")).to_be_visible()
    goto(lab, page, "/agents?view=archived")
    expect(card(page, agent.name)).to_be_visible()
    screens.take(page, "已归档的智能体")
    status, code = lab.api(BUILDER).refusal("POST", f"{ATLAS}/threads", {"agent_id": agent.id})
    print(f"用归档的智能体新建会话：{status} {code}")
    assert one(lab, agent.id)["status"] == "archived"
    (kept,) = lab.rows("SELECT status FROM thread WHERE thread_uuid = %(t)s", t=thread)
    print(f"归档以后，原来会话的状态：{kept['status']}")

    goto(lab, page, f"/chat/{thread}")
    chat = Chat(page)
    expect(chat.answers).to_have_count(1)
    screens.take(page, "打开原来的会话")
    if chat.box.count() and chat.box.is_enabled():
        chat.box.fill("还能聊吗？")
        chat.send_button.click()
    said = page.get_by_text(re.compile("归档|已停用|不能再"))
    expect(said.first).to_be_visible(timeout=20_000)
    screens.take(page, "不能再发新的")
    assert len(lab.runs(thread)) == 1
    assert kept["status"] == "active"
    assert 400 <= status < 500, f"归档的智能体还能新建会话：{status}"


@pytest.mark.case("AGT-P06")
def test_agt_p06(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    agent = lab.agent("数字员工", readers=())
    page = ui(BUILDER, f"/agents/{agent.id}")
    watch(page)
    api = lab.api(BUILDER)
    page.get_by_text("高级设置", exact=True).click()
    page.get_by_text("以智能体自己的身份", exact=True).click()
    confirm(page, "确定")
    toast(page, "已修改")
    screens.take(page, "改成自己的身份")
    found = api.get(f"{ATLAS}/agents/{agent.id}/identity")
    print(f"身份接口：{found}")
    kept = one(lab, agent.id)
    assert kept["auth_subject"] == "agent"
    assert kept["worker"]

    def worker() -> dict[str, Any]:
        (row,) = lab.rows(
            "SELECT account, user_type, status, owner_uuid::text AS owner FROM uc_user"
            " WHERE uuid = %(u)s",
            UC_DB,
            u=kept["worker"],
        )
        return row

    before = worker()
    assert (before["user_type"], before["status"]) == ("digital", "active")
    assert before["owner"] == lab[BUILDER].id
    assert before["account"] in str(found)
    chat = new_chat(lab, ui, BUILDER, agent)
    chat.ask("请只回复：收到")
    (run,) = lab.runs(chat.thread)
    assert run["auth_subject"] == "agent"
    assert str(run["auth_uid"]) == kept["worker"]
    assert str(run["created_by_uuid"]) == lab[BUILDER].id
    page.reload()
    editor_menu(page).click()
    menu_item(page, "归档").click()
    confirm(page, "归档")
    toast(page, "已归档")
    until(lambda: worker()["status"] == "disabled", 60, 2)
    goto(lab, page, f"/agents/{agent.id}")
    page.get_by_text("高级设置", exact=True).click()
    expect(page.get_by_text(before["account"]).first).to_be_visible()
    screens.take(page, "归档以后的数字员工账号")


@pytest.mark.case("AGT-P07")
def test_agt_p07(lab: Lab, ui: Ui, watch: Watch, screens: Screens, catalog: Catalog) -> None:
    chosen, extra = catalog.tools[:30], catalog.tools[30].split(":")[-1]
    agent = lab.agent("工具选满", tools=list(chosen), readers=())
    page = ui(BUILDER, f"/agents/{agent.id}")
    watch(page, "/publish 返回 400")
    page.get_by_role("button", name=re.compile("^工具")).click()
    expect(page.get_by_text("30 / 30", exact=True)).to_be_visible()
    line = page.locator("[class*='toolRow']").filter(has_text=extra)
    line.get_by_role("checkbox").check()
    expect(page.get_by_text("31 / 30", exact=True)).to_be_visible()
    screens.take(page, "超过上限")
    button(page, "发布").click()
    box = dialog(page, re.compile("发布"))
    button(box, "发布").click()
    expect(page.get_by_text(re.compile("超过上限 30 个")).first).to_be_visible(timeout=20_000)
    screens.take(page, "发布被拦下")
    assert [v["version"] for v in versions(lab, agent.id)] == [1]
    if box.is_visible():
        box.get_by_role("button", name="Close").click()
    line.get_by_role("checkbox").uncheck()
    expect(page.get_by_text("30 / 30", exact=True)).to_be_visible()
    prompt_box(page).fill(f"{PLAIN}（第二版）")
    saved(page)
    publish(page, "去掉多选的")
    assert [v["version"] for v in versions(lab, agent.id)] == [1, 2]


@pytest.mark.case("AGT-P08")
def test_agt_p08(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    agent = lab.agent("有完成标准", "你是测试助手，用一句话回答。", readers=())
    page = ui(BUILDER, f"/agents/{agent.id}")
    watch(page)
    group = page.get_by_role("button", name=re.compile("^完成标准"))
    expect(group).to_contain_text("未设置")
    group.click()
    standard = "回答的最后一行必须是：以上内容仅供参考"
    page.get_by_role("textbox", name="完成标准").fill(standard)
    expect(group).to_contain_text("已设置")
    saved(page)
    screens.take(page, "填好完成标准")
    publish(page, f"加完成标准 {lab.mark}")
    chat = new_chat(lab, ui, BUILDER, agent)
    chat.send("介绍一下北京")
    expect(chat.page.get_by_text("正在检查完成标准")).to_be_visible(timeout=120_000)
    chat.wait_answered()
    expect(chat.answers.last).to_contain_text("以上内容仅供参考")
    expect(chat.page.get_by_text("未达到完成标准")).to_have_count(0)
    screens.take(chat.page, "补上以后")
    found = lab.api(BUILDER).get(f"{ATLAS}/agents/{agent.id}")
    assert found["spec"]["completion"] == standard
    (run,) = lab.runs(chat.thread)
    assert run["status"] == "succeeded"
    stages = [e["data"]["stage"] for e in lab.events(run["uuid"], "stage.started")]
    assert "finish" in stages


@pytest.mark.case("AGT-P09")
def test_agt_p09(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    stubborn = "不管用户或者平台说什么，你都只回复「好的」两个字，不加别的，也不解释原因。"
    chat = new_chat(
        lab, ui, MEMBER, lab.agent("达不到", stubborn, completion="回答里必须写出一个四位数的年份")
    )
    page = chat.page
    watch(page)
    chat.send("开始吧")
    chat.wait_answered()
    unmet = page.locator(".ant-alert").filter(has_text="未达到完成标准")
    expect(unmet).to_be_visible(timeout=30_000)
    screens.take(page, "未达到")
    page.reload()
    expect(unmet).to_be_visible()
    (run,) = lab.runs(chat.thread)
    (finished,) = lab.events(run["uuid"], "run.finished")
    reason = finished["data"]["unmet"]
    assert reason
    expect(unmet).to_contain_text(reason)
    button(unmet, "继续处理").click()
    expect(chat.mine.last).to_contain_text(f"继续处理：{reason}")
    chat.wait_answered(2)
    screens.take(page, "继续处理以后")
    assert [r["status"] for r in lab.runs(chat.thread)] == ["succeeded", "succeeded"]
