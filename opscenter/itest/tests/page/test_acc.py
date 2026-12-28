from __future__ import annotations

import re
from collections.abc import Callable

import pytest
from atlas_itest.browser import PageProblems, Screens, button, row
from atlas_itest.plugin import Companies
from atlas_itest.walk import quiet
from conftest import OPS, UI, Desk
from playwright.sync_api import Locator, Page, expect

PageAs = Callable[..., Page]
Console = Callable[..., Page]
Watch = Callable[..., PageProblems]
OPERATOR, DUTY = "平台运营员", "平台值班员"
NO_WRITE, NO_OWNER = "无编辑权限", "需要 Owner 权限"
MENUS = ["企业", "智能平台", "数据平台", "系统"]
Action = tuple[bool, str]


def tops(page: Page) -> list[str]:
    found = page.locator("header nav a, header nav button").all_inner_texts()
    return [t.strip() for t in found if t.strip()]


def side(page: Page) -> list[str]:
    return [t.strip() for t in page.locator("aside a").all_inner_texts()]


def actions(page: Page, scope: Locator) -> dict[str, Action]:
    found: dict[str, Action] = {}
    for b in scope.get_by_role("button").all():
        name = "".join(b.inner_text().split())
        if name:
            found[name] = (b.is_enabled(), b.get_attribute("title") or "")
    more = scope.get_by_role("button", name="更多操作")
    if more.count():
        more.first.click()
        popup = page.locator(".ant-dropdown:not(.ant-dropdown-hidden)").last
        expect(popup).to_be_visible()
        for item in popup.get_by_role("menuitem").all():
            why = item.locator("[title]")
            hint = item.get_attribute("title") or (
                why.first.get_attribute("title") if why.count() else ""
            )
            enabled = item.get_attribute("aria-disabled") != "true"
            found[item.inner_text().strip()] = (enabled, hint or "")
        page.keyboard.press("Escape")
        expect(popup).to_be_hidden()
    return found


def head(page: Page) -> Locator:
    return page.locator("h1").first.locator("xpath=ancestor::*[.//button][1]")


def opened(page: Page, base: str, path: str) -> None:
    page.goto(f"{base}{path}")
    quiet(page)


@pytest.mark.case("ACC-P02")
def test_acc_p02(
    desk: Desk,
    companies: Companies,
    page_as: PageAs,
    console: Console,
    watch: Watch,
    screens: Screens,
) -> None:
    base, staff = desk.config.base_url, companies["platform"]
    company = desk.open("看权限", "atlas", first_login=False)
    desk.api.post(f"{OPS}/tenants/{company.id}/suspend", {"reason": "看不同级别的按钮"})
    desk.settled(company)
    stopped = f"{UI}/tenants/{company.id}"

    page = page_as(staff, OPERATOR, f"{UI}/tenants")
    watch(page)
    quiet(page)
    assert tops(page) == ["企业"]
    assert side(page) == ["企业列表", "自助注册"]
    expect(button(page, "开通企业")).to_be_enabled()
    screens.take(page, "运营员的菜单")
    opened(page, base, stopped)
    can = actions(page, head(page))
    print("运营员：", can)
    screens.take(page, "运营员看已停用的企业")
    assert can["恢复"][0]
    assert can["关闭企业"] == (False, NO_OWNER)

    page = page_as(staff, DUTY, f"{UI}/tenants")
    watch(page)
    quiet(page)
    assert tops(page) == MENUS
    new = button(page, "开通企业")
    expect(new).to_be_disabled()
    expect(new).to_have_attribute("title", NO_WRITE)
    lines = page.locator("main tbody tr.ant-table-row")
    for i in range(lines.count()):
        can = actions(page, lines.nth(i))
        print(lines.nth(i).locator("b").first.inner_text(), can)
        assert can.get("编辑", (False, NO_WRITE)) == (False, NO_WRITE)
        assert not any(enabled for enabled, _ in can.values())
        assert all(why for _, why in can.values())
    screens.take(page, "值班员的企业列表")
    opened(page, base, f"{UI}/params")
    shown = page.locator("main tbody tr.ant-table-row")
    can = actions(page, shown.first)
    assert shown.first.locator("td").nth(1).inner_text().strip()
    assert can == {"编辑": (False, NO_WRITE), "修改记录": (True, "")}
    shown.first.get_by_role("button", name="更多操作").click()
    popup = page.locator(".ant-dropdown:not(.ant-dropdown-hidden)").last
    popup.get_by_role("menuitem", name="修改记录").click()
    expect(page.locator(".ant-drawer-open")).to_contain_text("修改记录")
    quiet(page)
    screens.take(page, "值班员看参数的修改记录")

    page = console(f"{UI}/tenants")
    watch(page)
    quiet(page)
    assert tops(page) == MENUS
    expect(button(page, "开通企业")).to_be_enabled()
    can = actions(page, row(page, company.code))
    print("管理员：", can)
    assert all(enabled for enabled, _ in can.values()) and "编辑" in can
    opened(page, base, stopped)
    can = actions(page, head(page))
    screens.take(page, "管理员看已停用的企业")
    assert can["恢复"][0] and can["关闭企业"][0]


@pytest.mark.case("MKT-P04")
def test_mkt_p04(
    desk: Desk, companies: Companies, page_as: PageAs, watch: Watch, screens: Screens
) -> None:
    base = desk.config.base_url
    may = {"查看", "版本记录", "参数映射"}
    pages = {
        "模型市场": "/modelgateway-ops-ui/market",
        "技能市场": "/skill-ops-ui/market",
        "沙箱模板": "/atlas-ops-ui/templates",
        "记忆作用域": "/memory-ops-ui/scopes",
    }
    page = page_as(companies["platform"], DUTY, pages["模型市场"])
    watch(page)
    for name, path in pages.items():
        opened(page, base, path)
        assert side(page) == list(pages)
        lines = page.locator("main tbody tr.ant-table-row")
        expect(lines.first).to_be_visible()
        can = actions(page, page.locator("main").first)
        for i in range(lines.count()):
            can |= actions(page, lines.nth(i))
        print(name, lines.count(), "行：", can)
        screens.take(page, name)
        blocked = {n: why for n, (enabled, why) in can.items() if not enabled}
        assert {n for n, (enabled, _) in can.items() if enabled} <= may, can
        assert blocked and all(why in (NO_WRITE, NO_OWNER) for why in blocked.values()), can


@pytest.mark.case("TPL-P02")
def test_tpl_p02(
    desk: Desk, companies: Companies, page_as: PageAs, watch: Watch, screens: Screens
) -> None:
    page = page_as(companies["platform"], DUTY, f"{UI}/template")
    watch(page)
    quiet(page)
    expect(page.locator("main .ant-skeleton-button")).to_have_count(0, timeout=30_000)
    lines = page.locator("main tbody tr.ant-table-row")
    names = lines.locator("b").all_inner_texts()
    print("配置项：", names)
    screens.take(page, "开通模板")
    assert {"默认模型", "默认技能", "默认 MCP 服务", "默认智能体"} <= set(names)
    assert any("默认配额" in n for n in names)
    assert all("加载失败" not in t for t in lines.all_inner_texts())
    for name in names:
        line = row(page, name)
        expect(line.get_by_text("查看", exact=True)).to_be_visible()
        value = [t for t in line.locator(".ant-tag").all_inner_texts() if "不限" not in t]
        line.get_by_text("查看", exact=True).click()
        box = page.locator(".ant-drawer-open, .ant-modal-wrap:visible").last
        expect(box).to_be_visible()
        quiet(page)
        page.wait_for_timeout(500)
        screens.take(page, name.replace("（", "-").replace("）", ""))
        for text in value:
            for part in text.rsplit(" ", 1) if "配额" in name else [text]:
                seen = box.inner_text() + " ".join(
                    i.input_value() for i in box.locator("input").all()
                )
                assert part in seen, f"{name} 里没有 {part}"
        live = [
            "".join(b.inner_text().split())
            for b in box.get_by_role("button").all()
            if b.is_enabled() and b.inner_text().strip()
        ]
        print(name, "能点的：", live)
        assert not [t for t in live if re.search("保存|添加|移除|编辑|删除", t)], live
        page.keyboard.press("Escape")
        expect(page.locator(".ant-drawer-open, .ant-modal-wrap:visible")).to_have_count(0)
