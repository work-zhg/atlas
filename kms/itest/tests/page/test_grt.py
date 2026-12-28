from __future__ import annotations

from collections.abc import Callable

import pytest
from atlas_itest.browser import PageProblems, Screens, button, dialog, field, row_action
from atlas_itest.walk import quiet
from conftest import APP, OTHER, SECRET, TestKey, asked, line, opened_text
from playwright.sync_api import Locator, Page, expect

UiAs = Callable[[str, str], Page]
Watch = Callable[..., PageProblems]
GRANTS = "SELECT caller_code, operation FROM kms_grant WHERE key_uuid = %(k)s ORDER BY 1, 2"


def callers(page: Page) -> None:
    page.reload()
    quiet(page)
    page.get_by_role("tab", name="授权应用").click()
    quiet(page)


def drop_op(box: Locator, name: str) -> None:
    chip = box.locator(".ant-select-selection-item").filter(has_text=name)
    chip.locator(".ant-select-selection-item-remove").click()


@pytest.mark.case("GRT-P01")
def test_grt_p01(ui_as: UiAs, key: TestKey, editor: str, watch: Watch, screens: Screens) -> None:
    key.allow({APP: ["encrypt", "decrypt"]})
    refused = key.encrypt(OTHER)
    print("没授权：", refused.status, refused.code, refused.message)
    assert (refused.status, refused.code) == (403, "NOT_GRANTED")
    assert OTHER in refused.message and "加密" in refused.message
    page = ui_as(editor, f"/keys/{key.id}")
    watch(page)
    callers(page)
    notice = page.locator(".ant-alert").filter(has_text=OTHER)
    expect(notice).to_contain_text(f"应用「{OTHER}」未授权，请求被拒绝（20")
    screens.take(page, "提醒未授权")
    button(notice, "授权").click()
    box = dialog(page, "添加授权")
    expect(field(box, "应用编码")).to_have_value(OTHER)
    drop_op(box, "解密")
    screens.take(page, "只选加密")
    button(box, "保存").click()
    expect(line(page, OTHER)).to_contain_text("加密")
    expect(line(page, OTHER)).not_to_contain_text("解密")
    screens.take(page, "授权以后")
    sealed = key.encrypt(OTHER)
    assert sealed.status == 200
    still = key.decrypt(sealed.body["ciphertext"], OTHER)
    assert (still.status, still.code) == (403, "NOT_GRANTED")
    row_action(page, line(page, OTHER), "编辑")
    box = dialog(page, "编辑授权")
    box.locator(".ant-select").click()
    popup = page.locator(".ant-select-dropdown:not(.ant-select-dropdown-hidden)").last
    popup.get_by_title("解密", exact=True).click()
    box.get_by_text("编辑授权").click()
    expect(popup).to_be_hidden()
    button(box, "保存").click()
    expect(line(page, OTHER)).to_contain_text("解密")
    screens.take(page, "加上解密")
    assert opened_text(key.decrypt(sealed.body["ciphertext"], OTHER)) == SECRET
    held = [g["operation"] for g in key.rows(GRANTS) if g["caller_code"] == OTHER]
    assert held == ["decrypt", "encrypt"]
    denied = [
        (a["outcome"], a["reason"], a["caller_code"])
        for a in key.audits("encrypt")
        if a["outcome"] != "ok"
    ]
    assert denied == [("denied", "not_granted", OTHER)]
    assert len(key.audits("grant")) == 2


@pytest.mark.case("GRT-P02")
def test_grt_p02(ui_as: UiAs, key: TestKey, editor: str, watch: Watch, screens: Screens) -> None:
    both = ["encrypt", "decrypt"]
    key.allow({APP: both, OTHER: both})
    sealed = key.encrypt().body["ciphertext"]
    assert key.decrypt(sealed, OTHER).status == 200
    page = ui_as(editor, f"/keys/{key.id}")
    watch(page)
    callers(page)
    row_action(page, line(page, OTHER), "取消授权")
    box = asked(page, f"取消「{OTHER}」的授权？")
    expect(box).to_contain_text("该应用立即不能使用此密钥")
    screens.take(page, "取消之前")
    button(box, "取消授权").click()
    expect(line(page, OTHER)).to_have_count(0)
    refused = key.decrypt(sealed, OTHER)
    assert (refused.status, refused.code) == (403, "NOT_GRANTED")
    assert opened_text(key.decrypt(sealed)) == SECRET
    screens.take(page, "取消以后")
    assert key.rows(GRANTS) == [
        {"caller_code": APP, "operation": op} for op in ("decrypt", "encrypt")
    ]
    assert [a["params"]["caller"] for a in key.audits("revoke")] == [OTHER]
