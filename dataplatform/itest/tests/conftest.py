from __future__ import annotations

from collections.abc import Callable

import pytest
from atlas_itest.walk import quiet
from playwright.sync_api import Locator, Page, expect

pytest_plugins = ["atlas_itest.plugin"]

UI = "/dataplatform-ops-ui/runs"
PROXY = "/opscenter/api/systems/dataplatform/proxy/pipeline"
DATABASE = "atlas_dataplatform"


@pytest.fixture
def ui(console: Callable[..., Page]) -> Callable[..., Page]:
    def get(query: str = "") -> Page:
        page = console(f"{UI}{query}")
        quiet(page)
        return page

    return get


def drawer(page: Page) -> Locator:
    found = page.locator(".ant-drawer-open").last
    expect(found).to_be_visible()
    quiet(page)
    page.wait_for_timeout(400)
    return found


def shut(page: Page) -> None:
    page.locator(".ant-drawer-open .ant-drawer-close").last.click()
    expect(page.locator(".ant-drawer-open")).to_have_count(0)


def panel(page: Page, name: str) -> Locator:
    page.locator("main").get_by_role("button", name="更多操作").first.click()
    popup = page.locator(".ant-dropdown:not(.ant-dropdown-hidden)").last
    popup.get_by_role("menuitem", name=name).click()
    return drawer(page)
