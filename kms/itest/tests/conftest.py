from __future__ import annotations

from collections.abc import Callable

import pytest
from atlas_itest.api import Api
from atlas_itest.browser import button
from atlas_itest.walk import quiet
from playwright.sync_api import Locator, Page, expect

pytest_plugins = ["atlas_itest.plugin"]

UI = "/kms-ui"
KMS = "/kms/v1"
DATABASE = "atlas_kms"


@pytest.fixture
def ui(console: Callable[..., Page]) -> Callable[[str], Page]:
    def get(path: str) -> Page:
        page = console(f"{UI}{path}")
        quiet(page)
        return page

    return get


@pytest.fixture
def key(ops: Api) -> dict[str, str]:
    items = ops.get(f"{KMS}/keys")["items"]
    return next(k for k in items if k["code"].startswith("itest."))


def drawer(page: Page, title: str) -> Locator:
    found = page.locator(".ant-drawer-open").filter(has_text=title).last
    expect(found).to_be_visible()
    quiet(page)
    return found


def shut(page: Page) -> None:
    page.locator(".ant-drawer-open .ant-drawer-close").last.click()
    expect(page.locator(".ant-drawer-open")).to_have_count(0)


def more(page: Page, name: str) -> None:
    head = page.locator("main")
    head.get_by_role("button", name="更多操作").first.click()
    popup = page.locator(".ant-dropdown:not(.ant-dropdown-hidden)").last
    popup.get_by_role("menuitem", name=name).click()


__all__ = ["DATABASE", "KMS", "UI", "button", "drawer", "more", "shut"]
