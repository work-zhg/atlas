from __future__ import annotations

import re
from collections.abc import Callable

import pytest
from atlas_itest.browser import (
    PageProblems,
    Screens,
    button,
    dialog,
    fill_sign_in,
    row,
    row_action,
    toast,
)
from conftest import ADMIN, ATLAS, BUILDER, Chat, Lab, goto
from playwright.sync_api import BrowserContext, Page, expect

Ui = Callable[[str, str], Page]
Watch = Callable[..., PageProblems]
NewContext = Callable[..., BrowserContext]
LOGIN = re.compile("/uc-ui/login")
CLOSED = {"模型账号": "/models/accounts", "企业设置": "/settings", "技能审批": "/skills/review"}


@pytest.mark.case("ENV-P02")
def test_env_p02(lab: Lab, ui: Ui, watch: Watch, screens: Screens, new_context: NewContext) -> None:
    who = lab.person("甲成员二", {"atlas": "ATLAS_MEMBER"})
    agent = lab.agent("一直开着", readers=(who,))
    thread = lab.chatted(who, agent, "只回复「收到」")
    page = ui(who, f"/chat/{thread}")
    chat = Chat(page)
    expect(chat.answers).to_have_count(1)

    boss = ui(ADMIN, "/")
    watch(boss)
    boss.goto(f"{lab.config.base_url}/uc-ui/users")
    boss.get_by_placeholder(re.compile("搜索")).first.fill(who)
    row_action(boss, row(boss, who), "停用")
    asked = boss.locator(".ant-modal-confirm").filter(has_text="停用用户")
    asked.get_by_placeholder(re.compile("停用原因")).fill("离职")
    button(asked, "停用").click()
    toast(boss, f"已停用 {who}")
    expect(row(boss, who)).to_contain_text("已停用")

    chat.box.fill("还能发吗")
    chat.send_button.click()
    page.wait_for_timeout(6000)
    screens.take(page, "停用以后发消息")
    after = page.locator("body").inner_text()
    moved = bool(LOGIN.search(page.url))
    told = moved or bool(re.search("停用|登录", after))
    assert moved or "发送失败" in after, f"{page.url}\n{after[-300:]}"
    assert len(lab.runs(thread)) == 1
    still = page.request.get(f"{lab.config.base_url}{ATLAS}/me").status
    print(f"停用以后，原来的登录还能打开页面：{still}")
    if not moved:
        page.context.clear_cookies()
        goto(lab, page, "/")
        expect(page).to_have_url(LOGIN)
    fill_sign_in(page, lab.company.code, lab[who].account, lab[who].password)
    expect(page.get_by_text(re.compile("停用")).first).to_be_visible()
    screens.take(page, "停用以后登录")
    (kept,) = lab.rows(
        "SELECT status, disabled_at, disabled_by::text AS by FROM uc_user WHERE uuid = %(u)s",
        "atlas_usercenter",
        u=lab[who].id,
    )
    assert (kept["status"], kept["by"]) == ("disabled", lab.admin_id)
    assert kept["disabled_at"]
    sessions = "SELECT 1 FROM uc_session WHERE user_uuid = %(u)s"
    assert lab.rows(sessions, "atlas_usercenter", u=lab[who].id) == []

    row_action(boss, row(boss, who), "启用")
    toast(boss, f"已启用 {who}")
    again = new_context().new_page()
    again.goto(f"{lab.config.base_url}/atlas-ui/chat/{thread}")
    expect(again).to_have_url(LOGIN)
    again.wait_for_load_state("networkidle")
    fill_sign_in(again, lab.company.code, lab[who].account, lab[who].password)
    expect(again).not_to_have_url(LOGIN, timeout=30_000)
    again.wait_for_load_state("networkidle")
    goto(lab, again, f"/chat/{thread}")
    expect(Chat(again).answers).to_have_count(1)
    assert lab.api(who).status("GET", f"{ATLAS}/me") == 200
    assert told, f"停用以后发消息，没说账号已停用：{after[-160:]}"
    assert still in (401, 403), f"停用以后，原来的登录还能用：{still}"


@pytest.mark.case("ENV-P03")
def test_env_p03(lab: Lab, ui: Ui, screens: Screens) -> None:
    who = lab.person("甲无角色")
    page = ui(who, "/")
    expect(page.get_by_label("消息输入框")).to_be_visible()
    screens.take(page, "首页")
    problems = PageProblems(page)
    wrong = []
    for where, path in CLOSED.items():
        goto(lab, page, path)
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(800)
        screens.take(page, where)
        said = page.locator("body").inner_text()
        if not re.search("没有.{0,8}权限|无权|只有.{0,12}能", said):
            wrong.append(f"{where}：没有说明，现在在 {page.url}")
    wrong += [p for p in problems.take() if "返回 403" not in p]
    spec = lab.spec("你好", [])
    body = {"slug": lab.slug(), "name": lab.named("不该有"), "spec": spec}
    assert lab.api(who).refusal("POST", f"{ATLAS}/agents", body) == (403, "FORBIDDEN")
    made = "SELECT 1 FROM agent WHERE name = %(n)s"
    assert lab.rows(made, n=body["name"]) == []
    assert wrong == [], "\n".join(wrong)


@pytest.mark.case("BOT-P01")
def test_bot_p01(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    agent = lab.agent("没有机器人", readers=())
    page = ui(BUILDER, f"/agents/{agent.id}")
    watch(page)
    said = page.get_by_text(re.compile("未选择，通知由默认智能体的机器人发送"))
    group = page.get_by_role("button", name=re.compile("^机器人")).last
    group.click()
    expect(said).to_be_visible()
    button(page, "选择机器人").click()
    box = dialog(page, "选择机器人")
    expect(box).to_contain_text("机器人由管理员在消息服务创建")
    box.locator(".ant-select").click()
    expect(page.get_by_text("暂无可用机器人")).to_be_visible()
    screens.take(page, "没有可选的")
    assert box.locator("input").count() == 1
    assert box.locator("input[type='password'], textarea").count() == 0
    page.keyboard.press("Escape")
    button(box, "取消").click()
    page.reload()
    group.click()
    expect(said).to_be_visible()
    channel = lab.api(BUILDER).get(f"{ATLAS}/agents/{agent.id}/bots")["channels"][0]["code"]
    path = f"{ATLAS}/agents/{agent.id}/bots/{channel}/candidates"
    assert lab.api(BUILDER).get(path)["items"] == []
    assert lab.rows("SELECT 1 FROM agent_bot WHERE agent_uuid = %(a)s", a=agent.id) == []
