from __future__ import annotations

import re
from collections.abc import Callable

import pytest
from atlas_itest.browser import PageProblems, Screens, button
from atlas_itest.kit import Kit
from atlas_itest.walk import Walk, quiet
from conftest import MANAGER, UI
from playwright.sync_api import Page, expect

Ui = Callable[[str, str], Page]
Watch = Callable[..., PageProblems]
PAGES = {
    "我的渠道账号": "/",
    "机器人": "/bots",
    "消息记录": "/records",
    "账号匹配": "/matches",
}


@pytest.mark.case("UIX-P01")
def test_uix_p01(kit: Kit, ui: Ui, screens: Screens) -> None:
    page = ui(kit.person("甲消息管理员", MANAGER), "/")
    walk = Walk(page, screens, f"{kit.config.base_url}{UI}")
    walk.all(PAGES)
    for where, path in PAGES.items():
        page.goto(f"{kit.config.base_url}{UI}{path}")
        page.reload()
        quiet(page)
        if page.locator("h1").filter(has_text=where).count() == 0:
            walk.note(where, "刷新以后不在原来的页面")
    page.set_viewport_size({"width": 1280, "height": 800})
    walk.all({f"{where}-1280": path for where, path in PAGES.items()}, deep=False)
    assert walk.wrong == [], "\n".join(walk.wrong)


@pytest.mark.case("UIX-P02")
def test_uix_p02(kit: Kit, ui: Ui, watch: Watch, screens: Screens) -> None:
    page = ui(kit.person("甲成员一"), "/")
    watch(page, "返回 404")
    for where in ("机器人", "消息记录", "账号匹配"):
        page.goto(f"{kit.config.base_url}{UI}{PAGES[where]}")
        expect(page.get_by_text("无访问权限")).to_be_visible()
        expect(page.get_by_text("请联系企业管理员在用户中心授权")).to_be_visible()
        screens.take(page, where)
    page.goto(f"{kit.config.base_url}{UI}/no-such-page")
    quiet(page)
    screens.take(page, "不存在的地址")
    said = page.locator("body").inner_text()
    print("不存在的地址：", said[:200].replace("\n", " / "))
    assert re.search("不存在|找不到|没有这个页面", said)
    home = page.get_by_role("link", name=re.compile("首页|返回")).or_(
        page.get_by_role("button", name=re.compile("首页|返回"))
    )
    home.first.click()
    expect(page.locator("h1").filter(has_text="我的渠道账号")).to_be_visible()


@pytest.mark.case("UIX-P03")
def test_uix_p03(kit: Kit, ui: Ui, watch: Watch, screens: Screens) -> None:
    page = ui(kit.person("甲消息管理员", MANAGER), "/")
    watch(page, "返回 500", "Failed to fetch", "ERR_INTERNET_DISCONNECTED", "net::")
    broken = re.compile(r"/message/v1/bots(\?|$)")
    page.route(broken, lambda r: r.fulfill(status=500, json={"code": "INTERNAL"}))
    page.get_by_role("link", name="消息管理").click()
    retry = button(page, "重试").first
    expect(retry).to_be_visible(timeout=30_000)
    said = page.locator("main, body").last.inner_text()
    screens.take(page, "接口出错")
    print("出错时说：", said[-160:].replace("\n", " / "))
    page.unroute(broken)
    retry.click()
    expect(page.get_by_text("暂无机器人，创建后可在所属应用中选用")).to_be_visible()
    page.context.set_offline(True)
    page.get_by_role("link", name="消息记录").click()
    expect(page.get_by_text(re.compile("网络"))).to_be_visible(timeout=40_000)
    screens.take(page, "断网")
    expect(page.get_by_text("暂无消息记录")).to_have_count(0)
    page.context.set_offline(False)
    assert re.search("系统忙|稍后", said), said[-300:]
