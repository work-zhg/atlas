from __future__ import annotations

import re
import time

import pytest
from atlas_itest.api import Api
from atlas_itest.browser import button, dialog, field, row, row_action, toast
from atlas_itest.company import sign_in
from atlas_itest.kit import Kit, until
from conftest import ADMIN, UC, goto, pick_dept
from playwright.sync_api import Page, expect

PERMISSION_LAG_S = 330


def open_role(page: Page, name: str) -> None:
    page.locator("button.uc-li").filter(has_text=name).click()
    expect(page.locator(".ant-card").get_by_text(name, exact=True).first).to_be_visible()


def tab(page: Page, name: str):
    return page.get_by_role("tab", name=re.compile(f"^{name}"))


def count_of(page: Page, name: str) -> int:
    return int(re.search(r"\d+", tab(page, name).inner_text())[0])


def copy_as(page: Page, source: str, name: str, code: str) -> None:
    button(page, "复制").click()
    box = dialog(page, f"复制角色 · {source}")
    field(box, "角色名称").fill(name)
    field(box, "角色编码").fill(code)
    button(box, "保存").click()


@pytest.mark.case("ROL-P01")
def test_rol_p01(kit: Kit, ui, watch, screens) -> None:
    page = ui(ADMIN, "/perm/roles")
    watch(page, r"POST .*/roles 返回 409")
    code, name = f"T_{kit.mark}", kit.named("我的构建者")
    page.locator("button.uc-li").filter(has_text="ATLAS_BUILDER").click()
    card = page.locator(".ant-card").first
    expect(card.get_by_text("内置", exact=True)).to_be_visible()
    expect(button(card, "编辑")).to_have_count(0)
    expect(card.get_by_role("button", name="更多操作")).to_have_count(0)
    boxes = card.locator(".ant-tabs-tabpane-active input[type=checkbox]")
    expect(boxes.first).to_be_visible()
    assert boxes.count() == card.locator(".ant-tabs-tabpane-active input:disabled").count()
    expect(tab(page, "操作权限")).not_to_have_text(re.compile(" 0$"))
    operations, menus = count_of(page, "操作权限"), count_of(page, "菜单权限")
    screens.take(page, "内置角色")

    copy_as(page, "构建者", name, code)
    toast(page, "已保存")
    expect(card.get_by_text(code, exact=True)).to_be_visible()
    expect(tab(page, "操作权限")).to_have_text(re.compile(f" {operations}$"))
    expect(tab(page, "菜单权限")).to_have_text(re.compile(f" {menus}$"))
    expect(tab(page, "授权")).to_have_text(re.compile(" 0$"))
    chosen = card.locator(".ant-tabs-tabpane-active label.ant-checkbox-wrapper").filter(
        has=page.locator(".uc-mono")
    )
    target = chosen.filter(has=page.locator("input:checked")).first
    removed = target.locator(".uc-mono").inner_text()
    target.locator("input").uncheck()
    button(card, "保存").click()
    toast(page, "已保存；拥有者的权限随之更新")
    page.reload()
    open_role(page, name)
    again = chosen.filter(has_text=removed).first.locator("input")
    expect(again).to_be_visible()
    expect(again).not_to_be_checked()
    expect(tab(page, "操作权限")).to_have_text(re.compile(f" {operations - 1}$"))
    screens.take(page, "去掉一个操作")

    page.locator("button.uc-li").filter(has_text="ATLAS_BUILDER").click()
    expect(card.get_by_text("内置", exact=True)).to_be_visible()
    copy_as(page, "构建者", name, code)
    toast(page, "角色编码已存在")
    screens.take(page, "编码重复")

    roles = kit.rows(
        "SELECT uuid::text AS id, is_builtin, tenant_uuid::text AS tenant FROM uc_role"
        " WHERE code=%(c)s",
        c=code,
    )
    role_id = roles[0].pop("id")
    assert roles == [{"is_builtin": False, "tenant": kit.company.id}]
    kept = kit.rows("SELECT id FROM uc_role_operation WHERE role_uuid=%(i)s", i=role_id)
    source = kit.rows(
        "SELECT id FROM uc_role_operation WHERE role_uuid=%(i)s",
        i=kit.role("atlas", "ATLAS_BUILDER"),
    )
    assert len(kept) == len(source) - 1
    assert kit.rows("SELECT id FROM uc_grant WHERE role_uuid=%(i)s", i=role_id) == []


def _new_agent(api: Api, kit: Kit, slug: str) -> int:
    spec = {"system_prompt": "你是测试助手。", "model": {"model": kit.config.chat_model}}
    body = {"slug": slug, "name": slug, "spec": spec, "auth_subject": "user"}
    return api.status("POST", "/atlas/v1/agents", body)


@pytest.mark.case("ROL-P02")
def test_rol_p02(kit: Kit, ui, page_as, watch, screens) -> None:
    role = kit.copy_role("atlas", "ATLAS_BUILDER", "能建智能体")
    one = kit.person("甲成员一")
    kit.grant(role["id"], "role", ("user", kit[one].id))
    mine = page_as(kit.company, one, "/atlas-ui/agents")
    create = mine.get_by_role("button", name=re.compile("创建智能体|新建智能体")).or_(
        mine.get_by_role("link", name=re.compile("创建智能体|新建智能体"))
    )
    expect(create.first).to_be_visible()
    screens.take(mine, "有新建入口")
    api = sign_in(kit.config, kit.company, one)
    assert _new_agent(api, kit, f"t-{kit.mark.lower()}-a") == 201

    page = ui(ADMIN, "/perm/roles")
    watch(page)
    open_role(page, role["name"])
    card = page.locator(".ant-card").first
    expect(card.locator("input:checked").first).to_be_visible()
    target = card.locator("label.ant-checkbox-wrapper").filter(has_text="agent:create")
    expect(target).to_have_count(1)
    target.locator("input").uncheck()
    button(card, "保存").click()
    toast(page, "拥有者的权限随之更新")
    changed = time.monotonic()

    slug = f"t-{kit.mark.lower()}-b"
    tries = iter(range(100))
    until(lambda: _new_agent(api, kit, f"{slug}{next(tries)}") == 403, PERMISSION_LAG_S, 15)
    print(f"收回以后 {time.monotonic() - changed:.0f} 秒生效")
    mine.reload()
    expect(mine.get_by_text("通用助手").or_(mine.locator(".ant-empty")).first).to_be_visible()
    expect(create).to_have_count(0)
    screens.take(mine, "没有新建入口")
    assert _new_agent(api, kit, f"{slug}-last") == 403
    made = kit.db.rows("atlas", "SELECT slug FROM agent WHERE slug = %(s)s", s=f"{slug}-last")
    assert made == []
    audits = kit.audits(role["id"], "role.operations")
    assert len(audits) == 1


@pytest.mark.case("ROL-P03")
def test_rol_p03(kit: Kit, ui, watch, screens) -> None:
    role = kit.copy_role("atlas", "ATLAS_MEMBER", "临时角色")
    one = kit.person("甲成员一")
    kit.grant(role["id"], "role", ("user", kit[one].id))
    position = kit.named("临时岗位")
    kit.admin.post(
        f"{UC}/positions", {"code": f"P_{kit.mark}", "name": position, "role_ids": [role["id"]]}
    )
    page = ui(ADMIN, "/perm/roles")
    watch(page, r"roles/.* 返回 404")
    open_role(page, role["name"])
    page.locator(".ant-card").first.get_by_role("button", name="更多操作").click()
    page.get_by_role("menuitem", name="删除").click()
    confirm = page.locator(".ant-modal-confirm").filter(has_text=f"删除角色 · {role['name']}")
    expect(confirm).to_contain_text("将撤销 1 条授权")
    expect(confirm).to_contain_text(f"从岗位 {position} 的默认角色中移除")
    expect(confirm).to_contain_text("目前 1 人拥有该角色")
    screens.take(page, "删除之前的说明")
    button(confirm, "删除").click()
    toast(page, "已删除")
    expect(page.locator("button.uc-li").filter(has_text=role["name"])).to_have_count(0)
    goto(kit, page, "/uc-ui/perm/positions")
    expect(row(page, position)).to_be_visible()
    expect(row(page, position)).not_to_contain_text(role["name"])
    goto(kit, page, f"/uc-ui/users/{kit[one].id}")
    page.get_by_role("tab", name="权限").click()
    expect(page.get_by_text("没有任何角色")).to_be_visible()
    screens.take(page, "这个人没有角色了")
    for table in ("uc_grant", "uc_position_role"):
        assert kit.rows(f"SELECT id FROM {table} WHERE role_uuid=%(i)s", i=role["id"]) == []
    assert kit.rows("SELECT id FROM uc_role WHERE uuid=%(i)s", i=role["id"]) == []


@pytest.mark.case("ROL-P04")
def test_rol_p04(kit: Kit, ui, watch, screens) -> None:
    backend = kit.dept("后端组")
    kit.person("甲成员二", dept=backend)
    name, code = kit.named("后端工程师"), f"P_{kit.mark}"
    page = ui(ADMIN, "/perm/positions")
    watch(page, r"DELETE .*/positions/.* 返回 409")
    button(page, "新建岗位").click()
    box = dialog(page, "新建岗位")
    field(box, "岗位名称").fill(name)
    field(box, "岗位编码").fill(code)
    for role in ("ATLAS_MEMBER", "TF_TEAM_MEMBER"):
        box.locator("label.uc-opt").filter(has_text=role).locator("input").check()
    button(box, "保存").click()
    toast(page, "岗位已保存")
    line = row(page, name)
    expect(line).to_contain_text("Atlas · 成员")
    expect(line).to_contain_text("AI TeamFlow · 团队成员")
    screens.take(page, "建好岗位")

    button(line, "授予").click()
    box = dialog(page, f"授权 · 岗位「{name}」")
    pick_dept(page, box, backend.name)
    button(box, "授权").click()
    toast(page, "新增 1 条授权")
    expect(line).to_contain_text(backend.name)
    expect(line).to_contain_text("1 人")

    newcomer = kit.person("新人", dept=backend, active=False)
    person = ui(ADMIN, f"/users/{kit[newcomer].id}")
    watch(person)
    person.get_by_role("tab", name="权限").click()
    roles = person.locator(".ant-card").filter(has_text="各应用的有效角色").first
    lines = row(roles, name)
    expect(lines).to_have_count(2)
    grants = person.locator(".ant-card").filter(has_text="生效的授权").first
    expect(grants).to_contain_text(f"部门：{backend.name}（含下级）")
    screens.take(person, "新人自动有两个角色")

    button(line, "编辑").click()
    box = dialog(page, f"编辑岗位 · {name}")
    box.locator("label.uc-opt").filter(has_text="TF_TEAM_MEMBER").locator("input").uncheck()
    button(box, "保存").click()
    toast(page, "岗位已保存")
    person.reload()
    person.get_by_role("tab", name="权限").click()
    expect(lines).to_have_count(1)

    row_action(page, line, "删除")
    confirm = page.locator(".ant-modal-confirm").filter(has_text=f"删除岗位 · {name}")
    button(confirm, "删除").click()
    toast(page, re.compile("授权"))
    screens.take(page, "还有授权删不掉")

    found = kit.rows("SELECT uuid::text AS id FROM uc_position WHERE code=%(c)s", c=code)
    assert len(found) == 1
    grants = kit.rows(
        "SELECT kind, subject_type, dept_uuid::text AS dept FROM uc_grant"
        " WHERE position_uuid=%(i)s",
        i=found[0]["id"],
    )
    assert grants == [{"kind": "position", "subject_type": "dept", "dept": backend.id}]
    assert kit.rows("SELECT id FROM uc_grant WHERE user_uuid=%(i)s", i=kit[newcomer].id) == []
