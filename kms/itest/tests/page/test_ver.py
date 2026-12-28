from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta

import pytest
from atlas_itest.browser import PageProblems, Screens, button, row, row_action
from atlas_itest.walk import quiet
from conftest import KMS, SECRET, TestKey, asked, line, opened_text
from playwright.sync_api import Page, expect

Ui = Callable[[str], Page]
UiAs = Callable[[str, str], Page]
Watch = Callable[..., PageProblems]
OLD = "SELECT state, destroy_after FROM kms_key_version WHERE key_uuid = %(k)s AND version = %(v)s"


def rotated(key: TestKey) -> tuple[int, str]:
    sealed = key.encrypt().body
    key.does("rotate")
    return sealed["version"], sealed["ciphertext"]


@pytest.mark.case("VER-P01")
def test_ver_p01(ui_as: UiAs, key: TestKey, editor: str, watch: Watch, screens: Screens) -> None:
    old, sealed = rotated(key)
    fresh = key.encrypt().body["ciphertext"]
    assert opened_text(key.decrypt(sealed)) == SECRET
    page = ui_as(editor, f"/keys/{key.id}")
    watch(page)
    before, now = line(page, f"v{old}"), line(page, f"v{old + 1}")
    expect(before.locator("td").nth(3)).to_contain_text(f"{datetime.now():%Y-%m-%d}")
    expect(now).to_contain_text("主版本")
    expect(now.get_by_role("button")).to_have_count(0)
    screens.take(page, "版本列表")
    row_action(page, before, "停用")
    box = asked(page, f"停用版本 v{old}？")
    expect(box.locator(".ant-alert")).to_contain_text("仍有数据在使用该版本")
    screens.take(page, "提醒还在用")
    button(box, "停用").click()
    expect(before).to_contain_text("已停用")
    refused = key.decrypt(sealed)
    print("停用版本以后：", refused.status, refused.body)
    assert (refused.status, refused.code) == (403, "VERSION_UNUSABLE")
    assert refused.body["details"]["state"] == "disabled"
    assert "停用" in refused.message
    assert opened_text(key.decrypt(fresh)) == SECRET
    screens.take(page, "停用以后")
    row_action(page, before, "启用")
    expect(before).to_contain_text("可解密")
    assert opened_text(key.decrypt(sealed)) == SECRET
    (saved,) = key.rows(OLD, v=old)
    assert saved["state"] == "enabled"
    denied = [(a["outcome"], a["version"]) for a in key.audits("decrypt") if a["outcome"] != "ok"]
    assert denied == [("denied", old)]


@pytest.mark.case("VER-P02")
def test_ver_p02(ui: Ui, key: TestKey, watch: Watch, screens: Screens) -> None:
    old, sealed = rotated(key)
    key.does(f"versions/{old}/disable")
    assert key.decrypt(sealed).status == 403
    page = ui(f"/keys/{key.id}")
    watch(page)
    try:
        row_action(page, line(page, f"v{old}"), "计划销毁")
        box = asked(page, f"计划销毁版本 v{old}？")
        expect(box).to_contain_text("永久不能解密")
        expect(box.locator(".ant-alert")).to_contain_text("停用后仍有应用请求该版本")
        box.locator(".ant-segmented-item").filter(has_text="7 天").click()
        screens.take(page, "销毁之前")
        go = button(box, "计划销毁")
        expect(go).to_be_disabled()
        box.get_by_label("确认编码").fill(key.code)
        go.click()
        due = f"{datetime.now() + timedelta(days=7):%Y-%m-%d}"
        expect(line(page, f"v{old}")).to_contain_text("待销毁")
        expect(line(page, f"v{old}")).to_contain_text(f"{due} 销毁")
        screens.take(page, "等着销毁")
        page.goto(page.url.split("/keys/")[0] + "/keys")
        quiet(page)
        notice = page.locator("main .ant-alert").first
        expect(notice).to_contain_text(f"「{key.code}」的版本 v{old} 将于 {due} 销毁")
        expect(row(page, key.code)).to_contain_text("有版本待销毁")
        screens.take(page, "列表上的提醒")
        notice.get_by_text("查看").click()
        expect(page.locator("h1")).to_contain_text(key.code)
        row_action(page, line(page, f"v{old}"), "取消销毁")
        expect(line(page, f"v{old}")).to_contain_text("已停用")
    finally:
        left = next(v for v in key.now()["versions"] if v["version"] == old)
        if left["state"] == "pending_destroy":
            key.does(f"versions/{old}/cancel-destroy")
            pytest.fail("页面上没能取消销毁，用接口取消了")
    page.goto(page.url.split("/keys/")[0] + "/keys")
    quiet(page)
    expect(row(page, key.code)).to_have_count(1)
    expect(page.locator("main .ant-alert")).to_have_count(0)
    screens.take(page, "提醒没有了")
    path = f"{KMS}/keys/{key.id}/versions/{old}/schedule-destroy"
    short = key.ops.refusal("POST", path, {"days": 1, "confirm": key.code})
    assert short == (422, "DESTROY_DAYS")
    assert key.rows(OLD, v=old) == [{"state": "disabled", "destroy_after": None}]
    kept = key.rows(
        "SELECT version FROM kms_key_material WHERE key_uuid = %(k)s AND version = %(v)s", v=old
    )
    assert len(kept) == 1
    done = [a["action"] for a in key.audits("schedule_destroy", "cancel_destroy")]
    assert done == ["schedule_destroy", "cancel_destroy"]
    key.does(f"versions/{old}/enable")
