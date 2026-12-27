from __future__ import annotations

import re

import pytest
from atlas_itest.browser import button, dialog, row, row_action, toast
from atlas_itest.company import sign_in
from atlas_itest.kit import Kit, until
from conftest import ADMIN, UC, goto
from playwright.sync_api import Page, expect

PERMISSION_LAG_S = 330


def roles_card(page: Page):
    return page.locator(".ant-card-small").filter(
        has=page.locator(".ant-card-head-title").get_by_text("角色", exact=True)
    )


@pytest.mark.case("GRA-P01")
def test_gra_p01(kit: Kit, ui, page_as, watch, screens) -> None:
    one = kit.person("甲成员一")
    page = ui(ADMIN, "/perm/grants")
    watch(page)
    page.locator(".ant-segmented-item").filter(has_text="人员").click()
    page.locator(".uc-panel .ant-select").click()
    page.keyboard.type(one)
    popup = page.locator(".ant-select-dropdown:not(.ant-select-dropdown-hidden)").last
    popup.locator(".ant-select-item-option").filter(has_text=one).click()
    expect(page.get_by_role("heading", name=one)).to_be_visible()
    button(page, "授予角色").click()
    box = dialog(page, f"授予角色 · {one}")
    option = box.locator("label.uc-opt").filter(has_text="ATLAS_BUILDER")
    option.locator("input").check()
    button(box, "授权").click()
    toast(page, "已授予 1 项")
    line = row(roles_card(page), "构建者")
    expect(line).to_have_count(1)
    expect(line).to_contain_text("直接授权")
    screens.take(page, "授完角色")
    button(page, "授予角色").click()
    box = dialog(page, f"授予角色 · {one}")
    option = box.locator("label.uc-opt").filter(has_text="ATLAS_BUILDER")
    expect(option).to_contain_text("已授予")
    expect(option.locator("input")).to_be_disabled()
    button(box, "取消").click()

    mine = ui(one, "/me")
    mine.get_by_role("button", name="切换应用").click()
    link = mine.locator("a[href*='/atlas-ui']")
    expect(link).to_be_visible()
    screens.take(mine, "有智能体平台")
    link.click()
    mine.wait_for_url(re.compile("/atlas-ui"))
    expect(mine.get_by_label("消息输入框")).to_be_visible(timeout=30_000)
    goto(kit, mine, "/atlas-ui/agents")
    expect(button(mine, "创建智能体")).to_be_visible()
    screens.take(mine, "能建智能体")

    grants = kit.rows(
        "SELECT kind, subject_type, granted_by::text AS by FROM uc_grant WHERE user_uuid=%(i)s",
        i=kit[one].id,
    )
    assert grants == [{"kind": "role", "subject_type": "user", "by": kit.admin_id}]
    row_action(page, line, "撤销")
    confirm = page.locator(".ant-modal-confirm").filter(has_text="撤销授权")
    button(confirm, "撤销").click()
    toast(page, "已撤销")
    expect(line).to_have_count(0)
    assert kit.rows("SELECT id FROM uc_grant WHERE user_uuid=%(i)s", i=kit[one].id) == []

    me = sign_in(kit.config, kit.company, one)
    spec = {"model": {"model": kit.config.chat_model}}
    slug = f"g-{kit.mark.lower()}"
    tries = iter(range(100))

    def refused() -> bool:
        body = {"slug": f"{slug}-{next(tries)}", "name": slug, "spec": spec}
        return me.status("POST", "/atlas/v1/agents", body) == 403

    waited = until(refused, PERMISSION_LAG_S, 10)
    print(f"撤销以后 {waited:.0f} 秒生效")
    mine.reload()
    expect(mine.get_by_role("heading", name="智能体", exact=True)).to_be_visible()
    expect(mine.get_by_text("通用助手").first).to_be_visible()
    expect(button(mine, "创建智能体")).to_have_count(0)
    screens.take(mine, "撤销以后不能建了")
    audits = kit.rows(
        "SELECT action, actor_uuid::text AS actor FROM uc_audit_event"
        " WHERE action LIKE 'grant.%%' AND (target_name LIKE %(n)s OR detail::text LIKE %(n)s)"
        " ORDER BY id",
        n=f"%{one}%",
    )
    assert [a["actor"] for a in audits] == [kit.admin_id] * 2, audits


@pytest.mark.case("GRA-P02")
def test_gra_p02(kit: Kit, ui, watch, screens) -> None:
    research, market = kit.dept("研发部"), kit.dept("市场部")
    backend = kit.dept("后端组", research.id)
    one, two = kit.person("甲成员一", dept=research), kit.person("甲成员二", dept=backend)

    def roles(who: str) -> list[str]:
        found = kit.admin.get(f"{UC}/users/{kit[who].id}/effective")["roles"]
        return [r["name"] for r in found]

    page = ui(ADMIN, f"/perm/grants?subject=dept:{research.id}")
    watch(page)
    expect(page.get_by_role("heading", name=research.name)).to_be_visible()
    button(page, "授予角色").click()
    box = dialog(page, f"授予角色 · {research.name}")
    box.get_by_role("switch").click()
    box.locator("label.uc-opt").filter(has_text="ATLAS_MEMBER").locator("input").check()
    button(box, "授权").click()
    toast(page, "已授予 1 项")
    line = row(roles_card(page), "成员")
    expect(line).to_contain_text("仅本部门")
    assert (roles(one), roles(two)) == (["成员"], [])
    row_action(page, line, "改为含下级部门")
    toast(page, "已改为包含下级部门")
    expect(line).to_contain_text("含下级部门")
    assert roles(two) == ["成员"]
    screens.take(page, "含下级部门")

    goto(kit, page, f"/uc-ui/perm/grants?subject=user:{kit[two].id}")
    expect(page.get_by_role("heading", name=two)).to_be_visible()
    line = row(roles_card(page), "成员")
    expect(line).to_contain_text(f"继承自 {research.name}（含下级）")
    expect(line).to_contain_text("在来源处管理")
    expect(line.get_by_role("button")).to_have_count(0)
    screens.take(page, "继承来的授权")

    kit.admin.post(f"{UC}/depts/{market.id}/members/move-in", {"user_ids": [kit[two].id]})
    page.reload()
    expect(page.get_by_role("heading", name=two)).to_be_visible()
    expect(roles_card(page)).to_contain_text("没有角色")
    assert roles(two) == []
    grants = kit.rows(
        "SELECT subject_type, include_sub FROM uc_grant WHERE dept_uuid=%(i)s", i=research.id
    )
    assert grants == [{"subject_type": "dept", "include_sub": True}]
    assert kit.rows("SELECT id FROM uc_grant WHERE user_uuid=%(i)s", i=kit[two].id) == []


@pytest.mark.case("GRA-P03")
def test_gra_p03(kit: Kit, ui, watch, screens) -> None:
    boss = kit.person("甲用户管理员", {"用户中心": "UC_USER_ADMIN"})
    role = kit.copy_role("atlas", "ATLAS_MEMBER", "看谁有")
    research = kit.dept("研发部")
    one = kit.person("直接有", dept=research, active=False)
    two = kit.person("部门有", dept=research, active=False)
    three = kit.person("岗位有", active=False)
    position = kit.admin.post(
        f"{UC}/positions",
        {"code": f"P_{kit.mark}", "name": kit.named("岗"), "role_ids": [role["id"]]},
    )
    kit.grant(role["id"], "role", ("user", kit[one].id))
    kit.grant(role["id"], "role", ("dept", research.id))
    kit.grant(position["id"], "position", ("user", kit[three].id))
    kit.grant(position["id"], "position", ("user", kit[one].id))

    page = ui(boss, "/perm/roles")
    watch(page)
    page.locator("button.uc-li").filter(has_text=role["name"]).click()
    page.get_by_role("tab", name=re.compile("^授权")).click()
    card = page.locator(".ant-tabs-tabpane-active")
    for text in (one, research.name, kit.named("岗"), three):
        expect(card.get_by_text(text).first).to_be_visible()
    screens.take(page, "授权")
    holders = page.get_by_role("tab", name=re.compile("^拥有者"))
    expect(holders).to_contain_text("3")
    holders.click()
    lines = page.locator(".ant-tabs-tabpane-active tbody tr.ant-table-row")
    expect(lines).to_have_count(3)
    for who in (one, two, three):
        expect(lines.filter(has_text=who)).to_have_count(1)
    kit.admin.post(f"{UC}/users/{kit[two].id}/disable", {"reason": "离职"})
    page.reload()
    page.locator("button.uc-li").filter(has_text=role["name"]).click()
    holders.click()
    expect(lines.filter(has_text=two)).to_contain_text("已停用")
    screens.take(page, "拥有者")
