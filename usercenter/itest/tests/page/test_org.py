from __future__ import annotations

import re

import pytest
from atlas_itest.browser import button, dialog, field, menu_item, row, toast
from atlas_itest.kit import Dept, Kit
from conftest import (
    ADMIN,
    detail,
    goto,
    open_dept,
    pick_dept,
    pick_people,
    tree_node,
    tree_options,
)
from playwright.sync_api import Page, expect


def new_child(page: Page, parent: str, name: str) -> None:
    open_dept(page, parent)
    button(page, "新建子部门").click()
    box = dialog(page, f"新建子部门 · {parent}")
    field(box, "部门名称").fill(name)
    button(box, "保存").click()


def move_in(page: Page, dept: str, person: str) -> None:
    open_dept(page, dept)
    button(page, "调入成员").click()
    box = dialog(page, f"调入成员 · {dept}")
    pick_people(page, box, person)
    button(box, "调入").click()
    toast(page, "已调入 1 人")


def set_leader(page: Page, dept: str, person: str) -> None:
    button(page, "编辑").click()
    box = dialog(page, f"编辑部门 · {dept}")
    item = box.locator(".ant-form-item").filter(has_text="负责人").last
    item.locator(".ant-select").click()
    page.keyboard.type(person)
    popup = page.locator(".ant-select-dropdown:not(.ant-select-dropdown-hidden)").last
    popup.locator(".ant-select-item-option").filter(has_text=person).click()
    button(box, "保存").click()
    toast(page, "部门已保存")


def dept_row(kit: Kit, dept_id: str) -> dict:
    return kit.rows(
        "SELECT parent_uuid::text AS parent, leader_uuid::text AS leader, depth, path"
        " FROM uc_dept WHERE uuid = %(id)s",
        id=dept_id,
    )[0]


@pytest.mark.case("ORG-P01")
def test_org_p01(kit: Kit, ui, watch, screens) -> None:
    one, two = kit.person("甲成员一"), kit.person("甲成员二")
    research, backend = kit.named("研发部"), kit.named("后端组")
    page = ui(ADMIN, "/org")
    watch(page, r"/depts 返回 409")
    root = kit.company.name
    new_child(page, root, research)
    toast(page, f"已新建部门「{research}」")
    page.get_by_placeholder("搜索部门").fill(research)
    expect(tree_node(page, research)).to_have_count(1)
    new_child(page, research, backend)
    toast(page, f"已新建部门「{backend}」")
    open_dept(page, backend)
    expect(page.locator(".uc-sub").filter(has_text=f"{research} / {backend}").first).to_be_visible()
    screens.take(page, "建好两级部门")

    move_in(page, research, one)
    set_leader(page, research, one)
    leader = page.locator(".uc-stat").filter(has_text="负责人").first
    expect(leader).to_contain_text(one)
    move_in(page, backend, two)
    row(page, two).click()
    expect(detail(page, "直属上级")).to_contain_text(one)
    expect(detail(page, "直属上级")).to_contain_text("上级部门负责人")
    screens.take(page, "直属上级")

    goto(kit, page, "/uc-ui/org")
    new_child(page, root, research)
    toast(page, re.compile("同名"))
    screens.take(page, "同名部门")

    found = kit.rows(
        "SELECT uuid::text AS id, name FROM uc_dept WHERE name = ANY(%(n)s)", n=[research, backend]
    )
    ids = {d["name"]: d["id"] for d in found}
    assert len(found) == 2
    root_id = kit.rows(
        "SELECT parent_uuid::text AS p FROM uc_dept WHERE uuid=%(i)s", i=ids[research]
    )
    assert dept_row(kit, ids[research])["leader"] == kit[one].id
    assert dept_row(kit, ids[research])["depth"] == dept_row(kit, root_id[0]["p"])["depth"] + 1
    assert dept_row(kit, ids[backend])["parent"] == ids[research]
    for dept_id in ids.values():
        assert [a["actor"] for a in kit.audits(dept_id, "dept.create")] == [kit.admin_id]


@pytest.mark.case("ORG-P02")
def test_org_p02(kit: Kit, ui, watch, screens) -> None:
    research, market = kit.dept("研发部"), kit.dept("市场部")
    one = kit.person("甲成员一", dept=research)
    kit.admin.patch(f"/uc/api/v1/depts/{research.id}", {"leader_id": kit[one].id})
    page = ui(ADMIN, f"/users/{kit[one].id}")
    watch(page)
    button(page, "编辑").click()
    box = dialog(page, "编辑用户")
    pick_dept(page, box, market.name)
    button(box, "保存").click()
    toast(page, f"已自动清空「{research.name}」的负责人")
    screens.take(page, "调走负责人")

    goto(kit, page, "/uc-ui/org")
    open_dept(page, research.name)
    expect(page.locator(".uc-stat").filter(has_text="负责人").first).to_contain_text("未设置")
    expect(page.get_by_text("这个部门还没有成员")).to_be_visible()
    expect(row(page, one)).to_have_count(0)
    screens.take(page, "研发部没有负责人")

    assert dept_row(kit, research.id)["leader"] is None
    users = kit.rows("SELECT dept_uuid::text AS d FROM uc_user WHERE uuid=%(i)s", i=kit[one].id)
    assert users == [{"d": market.id}]
    assert len(kit.audits(research.id, "dept.leader_clear")) == 1


@pytest.mark.case("ORG-P03")
def test_org_p03(kit: Kit, ui, watch, screens) -> None:
    research, market = kit.dept("研发部"), kit.dept("市场部")
    backend, platform = kit.dept("后端组", research.id), kit.dept("平台组", research.id)
    two = kit.person("甲成员二", dept=backend)
    kit.grant(kit.role("atlas", "ATLAS_MEMBER"), "role", ("dept", research.id), include_sub=True)

    person = ui(ADMIN, f"/users/{kit[two].id}")
    watch(person)
    person.get_by_role("tab", name="权限").click()
    expect(person.get_by_text(f"部门：{research.name}（含下级）").first).to_be_visible()

    page = ui(ADMIN, "/org")
    watch(page)
    _open_edit(page, backend)
    box = dialog(page, f"编辑部门 · {backend.name}")
    pick_dept(page, box, market.name)
    button(box, "保存").click()
    confirm = page.locator(".ant-modal-confirm").filter(has_text="移动部门")
    expect(confirm).to_contain_text(f"{market.name} / {backend.name}")
    screens.take(page, "移动之前的说明")
    button(confirm, "确定").click()
    toast(page, "部门已保存")
    expect(
        page.locator(".uc-sub").filter(has_text=f"{market.name} / {backend.name}")
    ).to_be_visible()
    expect(row(page, two)).to_have_count(1)
    screens.take(page, "移动以后")

    person.reload()
    person.get_by_role("tab", name="权限").click()
    expect(person.get_by_text("没有任何角色")).to_be_visible()
    screens.take(person, "继承来的角色没有了")

    _open_edit(page, research)
    box = dialog(page, f"编辑部门 · {research.name}")
    box.locator(".ant-tree-select").click()
    names = tree_options(page)
    assert market.name in names
    assert not {platform.name, research.name} & names
    screens.take(page, "选不到自己的下级")

    moved, target = dept_row(kit, backend.id), dept_row(kit, market.id)
    assert moved["parent"] == market.id
    assert moved["path"].startswith(target["path"])
    users = kit.rows("SELECT dept_uuid::text AS d FROM uc_user WHERE uuid=%(i)s", i=kit[two].id)
    assert users == [{"d": backend.id}]


def _open_edit(page: Page, dept: Dept) -> None:
    open_dept(page, dept.name)
    button(page, "编辑").click()


@pytest.mark.case("ORG-P04")
def test_org_p04(kit: Kit, ui, watch, screens) -> None:
    research, spare = kit.dept("研发部"), kit.dept("临时组")
    kit.person("甲成员一", dept=research)
    kit.grant(kit.role("atlas", "ATLAS_MEMBER"), "role", ("dept", spare.id))
    page = ui(ADMIN, "/org")
    watch(page, r"depts/.* 返回 (404|409|400|422)")
    expect(page.get_by_role("heading", name=kit.company.name, exact=True)).to_be_visible()
    expect(page.get_by_role("button", name="更多", exact=True)).to_have_count(0)

    _delete(page, research)
    toast(page, re.compile("部门下还有"))
    screens.take(page, "有成员删不掉")
    _delete(page, spare)
    confirm = page.locator(".ant-modal-confirm").filter(has_text=f"删除部门 · {spare.name}")
    expect(confirm).to_contain_text("1 条角色授权、0 条数据授权")
    screens.take(page, "删除之前的说明")
    button(confirm, "删除").click()
    toast(page, "已删除")
    page.get_by_placeholder("搜索部门").fill(spare.name)
    expect(page.get_by_text("没有匹配的部门")).to_be_visible()

    left = kit.rows(
        "SELECT uuid::text AS id FROM uc_dept WHERE uuid = ANY(%(i)s::uuid[])",
        i=[research.id, spare.id],
    )
    assert left == [{"id": research.id}]
    assert kit.rows("SELECT id FROM uc_grant WHERE dept_uuid=%(i)s", i=spare.id) == []


def _delete(page: Page, dept: Dept) -> None:
    open_dept(page, dept.name)
    page.get_by_role("button", name="更多", exact=True).click()
    menu_item(page, "删除部门").click()
