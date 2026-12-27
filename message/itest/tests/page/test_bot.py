from __future__ import annotations

import re
from collections.abc import Callable

import pytest
from atlas_itest.api import Api
from atlas_itest.browser import PageProblems, Screens, button, choose, dialog, field
from atlas_itest.company import Company
from atlas_itest.kit import Kit
from conftest import API, MANAGER
from playwright.sync_api import Locator, Page, expect

Ui = Callable[[str, str], Page]
Watch = Callable[..., PageProblems]
ApiAs = Callable[[Company, str], Api]
EMPTY_BOTS = "暂无机器人，创建后可在所属应用中选用"


def picker(scope: Locator, label: str) -> Locator:
    title = scope.page.locator(".ant-form-item-label").get_by_text(label, exact=True)
    return scope.locator(".ant-form-item").filter(has=title).locator(".ant-select")


@pytest.mark.case("BOT-P01")
def test_bot_p01(kit: Kit, ui: Ui, api_as: ApiAs, watch: Watch, screens: Screens) -> None:
    who = kit.person("甲消息管理员", MANAGER)
    assert api_as(kit.company, who).get(f"{API}/bots")["total"] == 0
    page = ui(who, "/bots")
    watch(page)
    expect(page.get_by_text(EMPTY_BOTS)).to_be_visible()
    expect(button(page, "创建机器人")).to_be_visible()
    screens.take(page, "还没有机器人")
    page.get_by_role("link", name="消息记录").click()
    expect(page.get_by_text("暂无消息记录")).to_be_visible()
    screens.take(page, "还没有消息")
    page.get_by_role("link", name="账号匹配").click()
    expect(button(page, "批量匹配本页")).to_be_disabled()
    page.locator(".ant-select").filter(has_text="选择机器人").click()
    expect(page.locator(".ant-select-dropdown").get_by_text("暂无机器人")).to_be_visible()
    screens.take(page, "账号匹配")


@pytest.mark.case("BOT-P06")
def test_bot_p06(kit: Kit, ui: Ui, api_as: ApiAs, watch: Watch, screens: Screens) -> None:
    who = kit.person("甲消息管理员", MANAGER)
    page = ui(who, "/bots")
    watch(page, "/message/v1/bots 返回 422")
    button(page, "创建机器人").click()
    box = dialog(page, "创建机器人")
    name = kit.named("填错的")
    field(box, "名称").fill(name)
    choose(page, picker(box, "所属应用"), "Agent")
    choose(page, picker(box, "渠道"), "钉钉")
    steps = box.locator("ol li")
    expect(steps.first).to_be_visible()
    print("要做的几步：", steps.all_inner_texts())
    field(box, "Client ID").fill("demo_client_id")
    field(box, "Client Secret").fill("demo_client_secret")
    screens.take(page, "怎么填")
    button(box, "创建").click()
    said = page.locator(".ant-message-notice").filter(has_text=re.compile("凭据|验证失败"))
    expect(said.first).to_be_visible(timeout=30_000)
    print("凭据填错时说：", said.first.inner_text())
    screens.take(page, "凭据填错")
    expect(field(box, "名称")).to_have_value(name)
    expect(field(box, "Client ID")).to_have_value("demo_client_id")

    choose(page, picker(box, "渠道"), "钉钉群机器人")
    labels = box.locator(".ant-form-item-label").all_inner_texts()
    print("群机器人要填：", labels)
    address = next(x for x in labels if re.search("地址|Webhook", x))
    box.get_by_label(address).fill("https://example.com/robot/send?access_token=demo")
    button(box, "创建").click()
    said = page.locator(".ant-message-notice, .ant-form-item-explain-error").filter(
        has_text=re.compile("地址|Webhook")
    )
    expect(said.first).to_be_visible(timeout=30_000)
    print("地址不对时说：", said.first.inner_text())
    screens.take(page, "地址不对")
    button(box, "取消").click()
    page.reload()
    expect(page.get_by_text(EMPTY_BOTS)).to_be_visible()
    body = {
        "name": name,
        "system": "atlas",
        "channel": "dingtalk",
        "credential": {"client_id": "demo_client_id", "client_secret": "demo_client_secret"},
    }
    status, code = api_as(kit.company, who).refusal("POST", f"{API}/bots", body)
    print(status, code)
    assert status == 422
    made = "SELECT 1 FROM msg_bot WHERE name = %(n)s"
    assert kit.rows(made, n=name) == []
