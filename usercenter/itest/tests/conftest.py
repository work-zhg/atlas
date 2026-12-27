from __future__ import annotations

import re
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from atlas_itest.api import Api
from atlas_itest.company import Company
from atlas_itest.config import Config
from atlas_itest.db import Database
from atlas_itest.kit import Kit
from playwright.sync_api import Locator, Page, expect

pytest_plugins = ["atlas_itest.plugin"]

ADMIN = "甲管理员"
UC = "/uc/api/v1"
UI = "/uc-ui"
USERCENTER = "用户中心"


@pytest.fixture
def kit(
    config: Config,
    companies: Any,
    api_as: Callable[[Company, str], Api],
    db: Database,
    case_id: str,
    tmp_path: Path,
) -> Kit:
    base = companies["jia"]
    admin = api_as(base, ADMIN)
    copy = Company(base.id, base.code, base.name, str(tmp_path / "company.json"))
    copy.people[ADMIN] = base.people[ADMIN]
    mark = f"{case_id.replace('-', '')}{time.strftime('%H%M%S')}"
    return Kit(config, copy, admin, ADMIN, mark, db, "atlas_usercenter")


@pytest.fixture
def ui(kit: Kit, page_as: Callable[[Company, str, str], Page]) -> Callable[[str, str], Page]:
    return lambda who, path: page_as(kit.company, who, f"{UI}{path}")


def goto(kit: Kit, page: Page, path: str) -> None:
    page.goto(f"{kit.config.base_url}{path}")


def pick_people(page: Page, scope: Locator, *names: str) -> None:
    box = scope.locator(".ant-select").filter(has_text=re.compile("搜索姓名或账号")).last
    if box.count() == 0:
        box = scope.locator(".ant-select").last
    for name in names:
        box.click()
        page.keyboard.type(name)
        popup = page.locator(".ant-select-dropdown:not(.ant-select-dropdown-hidden)").last
        popup.locator(".ant-select-item-option").filter(has_text=name).first.click()
    scope.locator(".ant-modal-title").click()


def pick_dept(page: Page, scope: Locator, name: str) -> None:
    scope.locator(".ant-tree-select").first.click()
    popup = page.locator(".ant-select-dropdown:not(.ant-select-dropdown-hidden)").last
    option = popup.get_by_text(name, exact=True)
    expect(popup.locator(".ant-select-tree-title").first).to_be_visible()
    for turn in range(80):
        if option.count():
            break
        scroll_tree(popup, turn * 120)
    option.click()
    scope.locator(".ant-modal-title, h1").first.click()


def scroll_tree(popup: Locator, top: int) -> None:
    holder = popup.locator(".ant-select-tree-list-holder")
    holder.evaluate("(el, top) => { el.scrollTop = top }", top)
    holder.page.wait_for_timeout(40)


def tree_options(page: Page) -> set[str]:
    popup = page.locator(".ant-select-dropdown:not(.ant-select-dropdown-hidden)").last
    titles = popup.locator(".ant-select-tree-title")
    expect(titles.first).to_be_visible()
    names: set[str] = set()
    for turn in range(80):
        scroll_tree(popup, turn * 120)
        names.update(titles.all_inner_texts())
    return names


def tree_node(page: Page, name: str) -> Locator:
    return page.locator(".ant-tree-treenode").filter(has_text=name)


def open_dept(page: Page, name: str) -> None:
    page.get_by_placeholder("搜索部门").fill(name)
    tree_node(page, name).last.locator(".ant-tree-node-content-wrapper").click()
    expect(page.get_by_role("heading", name=name, exact=True)).to_be_visible()


def detail(page: Page, label: str) -> Locator:
    line = page.locator("tr.ant-descriptions-row").filter(
        has=page.locator(".ant-descriptions-item-label", has_text=re.compile(f"^{label}$"))
    )
    return line.locator(".ant-descriptions-item-content")


def sign_out(page: Page) -> None:
    page.get_by_role("button", name="我的账号").click()
    page.get_by_role("menuitem", name="退出登录").click()
    page.wait_for_url(re.compile(r"/uc-ui/login"))
