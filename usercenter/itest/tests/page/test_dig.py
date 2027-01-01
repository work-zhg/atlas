from __future__ import annotations

import re

import pytest
from atlas_itest.browser import button, dialog, row, row_action, search, toast
from atlas_itest.kit import Kit
from conftest import ADMIN, detail, goto
from playwright.sync_api import expect


@pytest.mark.case("DIG-P01")
def test_dig_p01(kit: Kit, ui, watch, screens) -> None:
    name = kit.named("数字员工")
    agent = kit.admin.post(
        "/atlas/v1/agents",
        {
            "slug": f"d-{kit.mark.lower()}",
            "name": name,
            "auth_subject": "agent",
            "spec": {"system_prompt": "你是测试助手。", "model": {"model": kit.config.chat_model}},
        },
    )
    if agent["status"] == "draft":
        kit.admin.post(f"/atlas/v1/agents/{agent['id']}/publish", {"note": "初版"})
    page = ui(ADMIN, "/digital")
    watch(page, r"POST .*/grants 返回 4\d\d")
    search(page, "搜索名称、账号", name)
    line = row(page, name)
    expect(line).to_have_count(1)
    expect(line).to_contain_text(ADMIN)
    expect(line).to_contain_text("Atlas")
    screens.take(page, "列表")
    line.click()
    expect(detail(page, "负责人")).to_contain_text(ADMIN)
    expect(detail(page, "能否登录")).to_contain_text("不能")
    for text in ("重置密码", "编辑"):
        expect(button(page, text)).to_have_count(0)
    screens.take(page, "详情")
    uid = page.url.rstrip("/").rsplit("/", 1)[1]

    goto(kit, page, f"/uc-ui/perm/grants?subject=user:{uid}")
    expect(page.get_by_role("heading", name=name)).to_be_visible()
    button(page, "授予角色").click()
    box = dialog(page, "授予角色")
    box.locator("label.uc-opt").filter(has_text="ATLAS_MEMBER").locator("input").check()
    button(box, "授权").click()
    toast(page, "已授予 1 项")
    expect(row(page, "成员")).to_have_count(1)
    button(page, "授予角色").click()
    box = dialog(page, "授予角色")
    box.locator("label.uc-opt").filter(has_text="UC_AUDITOR").locator("input").check()
    button(box, "授权").click()
    toast(page, "不能授给数字员工")
    screens.take(page, "用户中心的角色授不上")
    button(box, "取消").click()

    goto(kit, page, "/uc-ui/digital")
    search(page, "搜索名称、账号", name)
    expect(line).to_have_count(1)
    row_action(page, line, "停用")
    button(page.locator(".ant-modal-confirm").filter(has_text="停用"), "停用").click()
    toast(page, re.compile(f"已停用.*{name}"))
    expect(line).to_contain_text("已停用")
    row_action(page, line, "启用")
    toast(page, re.compile(f"已启用.*{name}"))
    expect(line).to_contain_text("正常")

    users = kit.rows(
        "SELECT user_type, owner_uuid::text AS owner, status FROM uc_user WHERE uuid=%(i)s", i=uid
    )
    assert users == [{"user_type": "digital", "owner": kit.admin_id, "status": "active"}]
    assert kit.rows("SELECT id FROM uc_user_credential WHERE user_uuid=%(i)s", i=uid) == []
