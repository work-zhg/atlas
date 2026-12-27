from __future__ import annotations

import re

import pytest
from atlas_itest.browser import button, dialog, row, row_action, toast
from atlas_itest.company import sign_in
from atlas_itest.kit import Kit, until
from conftest import ADMIN, pick_people
from playwright.sync_api import Locator, Page, expect

PERMISSION_LAG_S = 330
KNOWLEDGE = "/atlas-ui/knowledge"


def new_library(kit: Kit, who: str, what: str) -> dict:
    api = sign_in(kit.config, kit.company, who)
    made = api.post("/knowledge/v1/datasets", {"name": kit.named(what), "visibility": "private"})
    api.close()
    return made


def libraries(kit: Kit, page: Page) -> set[str]:
    answer = page.request.get(f"{kit.config.base_url}/knowledge/v1/datasets?limit=100")
    return {d["name"] for d in answer.json()["data"] if kit.mark in d["name"]}


def drawer(page: Page) -> Locator:
    return page.locator(".ant-drawer-open .ant-drawer-content")


def open_data(page: Page, name: str) -> Locator:
    page.get_by_placeholder("搜索数据名称或 Id").fill(name)
    line = row(page, name)
    expect(line).to_have_count(1)
    line.click()
    panel = drawer(page)
    expect(panel.get_by_role("heading", name=name)).to_be_visible()
    return panel


def add_acl(page: Page, panel: Locator, who: str, level: str) -> None:
    button(panel, "添加授权").click()
    box = dialog(page, "添加授权 · ")
    box.locator("label").filter(has_text=re.compile(f"^{level}$")).click()
    pick_people(page, box, who)
    button(box, "授权").click()
    toast(page, "新增 1 条")


@pytest.mark.case("DAT-P01")
def test_dat_p01(kit: Kit, ui, page_as, watch, screens) -> None:
    one = kit.person("甲成员一", {"用户中心": "UC_AUDITOR", "atlas": "ATLAS_BUILDER"})
    two = kit.person("甲成员二", {"atlas": "ATLAS_MEMBER"})
    library = new_library(kit, one, "库")
    name = library["name"]
    page = ui(one, "/perm/data")
    watch(page, r"data-acl/.* 返回 409")
    panel = open_data(page, name)
    expect(panel.get_by_text("Owner", exact=True).first).to_be_visible()
    acl = panel.locator(".ant-table-wrapper").first
    expect(row(acl, one)).to_have_count(1)
    expect(row(acl, two)).to_have_count(0)
    screens.take(page, "只有自己")

    add_acl(page, panel, two, "只读")
    expect(row(acl, two)).to_contain_text("只读")
    holders = panel.locator(".ant-table-wrapper").last
    expect(row(holders, two)).to_contain_text("只读")
    screens.take(page, "授给甲成员二")

    theirs = page_as(kit.company, two, KNOWLEDGE)
    watch(theirs)
    waited = until(lambda: name in libraries(kit, theirs), PERMISSION_LAG_S, 5)
    print(f"授权以后 {waited:.0f} 秒能看到")
    theirs.reload()
    expect(theirs.get_by_text(name).first).to_be_visible()
    theirs.get_by_text(name).first.click()
    expect(theirs.get_by_text(name).first).to_be_visible()
    expect(theirs.get_by_role("button", name=re.compile("上传|添加文档|新建文档"))).to_have_count(0)
    screens.take(theirs, "能看不能改")

    level = row(acl, two).locator(".ant-select")
    level.click()
    popup = page.locator(".ant-select-dropdown:not(.ant-select-dropdown-hidden)").last
    popup.locator(".ant-select-item-option").filter(has_text="读写").click()
    toast(page, "已改为「读写」")
    row_action(page, row(acl, two), "移除")
    toast(page, "已移除")
    expect(row(acl, two)).to_have_count(0)
    waited = until(lambda: name not in libraries(kit, theirs), PERMISSION_LAG_S, 5)
    print(f"移除以后 {waited:.0f} 秒看不到")
    row_action(page, row(acl, one), "移除")
    toast(page, re.compile("至少保留一名"))
    expect(row(acl, one)).to_have_count(1)
    screens.take(page, "不能移除自己")

    query = (
        "SELECT a.level FROM uc_data_acl a JOIN uc_data_object o ON o.uuid = a.data_object_uuid"
        " WHERE o.data_name = %(n)s AND a.user_uuid = %(u)s"
    )
    assert kit.rows(query, n=name, u=kit[two].id) == []
    assert kit.rows(query, n=name, u=kit[one].id) == [{"level": 3}]
    audits = kit.rows(
        "SELECT action, actor_uuid::text AS actor FROM uc_audit_event WHERE action LIKE"
        " 'data_acl.%%' AND action <> 'data_acl.api_write' AND target_name LIKE %(n)s ORDER BY id",
        n=f"%{name}",
    )
    assert audits == [
        {"action": a, "actor": kit[one].id}
        for a in ("data_acl.add", "data_acl.update", "data_acl.delete")
    ]


@pytest.mark.case("DAT-P02")
def test_dat_p02(kit: Kit, ui, page_as, watch, screens) -> None:
    one = kit.person("甲成员一", {"atlas": "ATLAS_BUILDER"})
    two = kit.person("甲成员二", {"atlas": "ATLAS_MEMBER"})
    first, second = (new_library(kit, one, f"库{n}")["name"] for n in "甲乙")
    theirs = page_as(kit.company, two, KNOWLEDGE)
    watch(theirs)
    assert libraries(kit, theirs) == set()

    page = ui(ADMIN, "/perm/data")
    watch(page)
    line = row(page.locator(".ant-card").filter(has_text="整类授权").first, "全部知识库")
    line.click()
    panel = drawer(page)
    add_acl(page, panel, two, "只读")
    expect(line).to_contain_text(f"{two} · 只读")
    screens.take(page, "整类授权")
    try:
        waited = until(lambda: libraries(kit, theirs) == {first, second}, PERMISSION_LAG_S, 5)
        print(f"整类授权以后 {waited:.0f} 秒看到两个")
        third = new_library(kit, one, "库丙")["name"]
        until(lambda: third in libraries(kit, theirs), PERMISSION_LAG_S, 5)
        theirs.reload()
        for name in (first, second, third):
            expect(theirs.get_by_text(name).first).to_be_visible()
        screens.take(theirs, "三个都能看到")
    finally:
        row_action(page, row(panel, two), "移除")
        toast(page, "已移除")
    waited = until(lambda: libraries(kit, theirs) == set(), PERMISSION_LAG_S, 10)
    print(f"移除以后 {waited:.0f} 秒都看不到")
    for table in ("uc_data_type_acl", "uc_data_acl"):
        assert kit.rows(f"SELECT id FROM {table} WHERE user_uuid=%(i)s", i=kit[two].id) == []


@pytest.mark.case("DAT-P03")
def test_dat_p03(kit: Kit, ui, watch, screens) -> None:
    auditor = kit.person("甲审计员", {"用户中心": "UC_AUDITOR"})
    name = new_library(kit, ADMIN, "别人的库")["name"]
    page = ui(auditor, "/perm/data")
    watch(page)
    panel = open_data(page, name)
    expect(panel.get_by_text("只有 Owner 可以修改这条数据的授权")).to_be_visible()
    acl = panel.locator(".ant-table-wrapper").first
    line = row(acl, ADMIN)
    expect(line).to_contain_text("Owner")
    expect(line.locator(".ant-select")).to_have_count(0)
    expect(line.get_by_role("button")).to_have_count(0)
    expect(button(panel, "添加授权")).to_have_count(0)
    screens.take(page, "只能看")
