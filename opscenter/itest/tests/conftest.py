from __future__ import annotations

import re

from atlas_itest.browser import button, dialog, menu_item
from atlas_itest.desk import BASIC, BOSS, OPS, Desk
from playwright.sync_api import Locator, Page, expect

pytest_plugins = ["atlas_itest.plugin"]

UI = "/opscenter-ui"

__all__ = ["BASIC", "BOSS", "OPS", "UI", "Desk"]


def detail(page: Page, label: str) -> Locator:
    cell = page.locator(".ant-descriptions-item").filter(
        has=page.locator(".ant-descriptions-item-label", has_text=re.compile(f"^{label}$"))
    )
    return cell.locator(".ant-descriptions-item-content").first


def tab(page: Page, name: str) -> Locator:
    page.get_by_role("tab", name=name, exact=True).click()
    return page.locator(".ant-tabs-tabpane-active")


def head_action(page: Page, name: str) -> None:
    head = page.locator("h1").first.locator("xpath=ancestor::*[.//button][1]")
    direct = button(head, name)
    if direct.count():
        direct.click()
        return
    head.get_by_role("button", name="更多操作").click()
    menu_item(page, name).click()


def head_actions(page: Page) -> dict[str, bool]:
    head = page.locator("h1").first.locator("xpath=ancestor::*[.//button][1]")
    more = head.get_by_role("button", name="更多操作")
    found = {
        re.sub(r"\s", "", b.inner_text()): b.is_enabled()
        for b in head.get_by_role("button").all()
        if b.inner_text().strip()
    }
    if more.count():
        more.click()
        popup = page.locator(".ant-dropdown:not(.ant-dropdown-hidden)").last
        expect(popup).to_be_visible()
        for item in popup.get_by_role("menuitem").all():
            found[item.inner_text().strip()] = item.get_attribute("aria-disabled") != "true"
        page.keyboard.press("Escape")
        page.locator("h1").first.click()
    return found


def confirm(page: Page, title: str, ok: str, text: str = "") -> None:
    box = dialog(page, title)
    if text:
        box.locator("input").fill(text)
    button(box, ok).click()
    expect(box).to_have_count(0)
