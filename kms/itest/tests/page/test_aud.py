from __future__ import annotations

from collections.abc import Callable
from uuid import uuid4

import pytest
from atlas_itest.browser import PageProblems, Screens, button, choose, labelled
from atlas_itest.plugin import Companies
from atlas_itest.walk import quiet
from conftest import APP, AUDITOR, OTHER, SECRET, TestKey, opened_text, shut
from playwright.sync_api import Locator, Page, expect

UiAs = Callable[[str, str], Page]
Watch = Callable[..., PageProblems]


def lines(page: Page) -> Locator:
    page.wait_for_timeout(600)
    quiet(page)
    return page.locator("tbody tr.ant-table-row")


@pytest.mark.case("AUD-P01")
def test_aud_p01(
    ui_as: UiAs, key: TestKey, companies: Companies, watch: Watch, screens: Screens
) -> None:
    key.allow({APP: ["encrypt", "decrypt"]})
    company, someone = companies["jia"].id, str(uuid4())
    sealed = key.encrypt().body["ciphertext"]
    good = key.decrypt(sealed, x_tenant_id=company, x_uid=someone)
    assert opened_text(good) == SECRET
    bad = key.decrypt(sealed, OTHER, x_tenant_id=company, x_uid=someone)
    assert bad.status == 403
    page = ui_as(AUDITOR, "/audit")
    watch(page)
    menu = labelled(page, "密钥")
    menu.click()
    popup = page.locator(".ant-select-dropdown:not(.ant-select-dropdown-hidden)").last
    offered = popup.locator(".ant-select-item-option").all_inner_texts()
    print("密钥能选的：", offered)
    screens.take(page, "选密钥")
    page.keyboard.press("Escape")
    if key.code in offered:
        choose(page, menu, key.code)
        by_menu = True
    else:
        page.goto(f"{page.url.split('?')[0]}?key={key.code}")
        by_menu = False
    first, second = lines(page).nth(0), lines(page).nth(1)
    for one, text, app in ((first, "拒绝", OTHER), (second, "成功", APP)):
        expect(one).to_contain_text("解密")
        expect(one).to_contain_text(text)
        expect(one.locator("td").nth(2)).to_have_text(app)
    screens.take(page, "两次解密")
    second.click()
    detail = page.locator(".ant-drawer-open").last
    for text in (APP, company, good.request_id, f"v{good.body['version']}"):
        expect(detail).to_contain_text(text)
    assert SECRET not in detail.inner_text() and good.body["plaintext"] not in detail.inner_text()
    screens.take(page, "成功的那条")
    shut(page)
    choose(page, labelled(page, "结果"), "拒绝或失败")
    shown = lines(page)
    expect(shown.first).to_contain_text("应用未授权该操作")
    assert all("成功" not in t for t in shown.all_inner_texts())
    screens.take(page, "只看拒绝的")
    search = page.get_by_placeholder("搜索操作人、请求 ID、企业 ID")
    search.fill(bad.request_id)
    expect(lines(page)).to_have_count(1)
    expect(lines(page).first).to_contain_text(OTHER)
    screens.take(page, "按请求 ID 找")
    search.fill("")
    labelled(page, "结果").hover()
    labelled(page, "结果").locator(".ant-select-clear").click()
    choose(page, labelled(page, "类型"), "管理操作")
    kinds = {t.split("\t")[0].strip() for t in lines(page).all_inner_texts()}
    print("管理操作：", kinds)
    screens.take(page, "管理操作")
    assert kinds and not kinds & {"加密", "解密", "重新加密", "数据密钥"}
    saved = key.audits("decrypt")
    assert [(a["caller_code"], a["request_id"]) for a in saved] == [
        (APP, good.request_id),
        (OTHER, bad.request_id),
    ]
    assert by_menu, "审计员在「密钥」筛选里选不到测试密钥"


@pytest.mark.case("AUD-P02")
def test_aud_p02(ui_as: UiAs, key: TestKey, watch: Watch, screens: Screens) -> None:
    page = ui_as(AUDITOR, "/keys")
    watch(page)
    side = page.locator("body").inner_text()
    assert "密钥" in side and "审计" in side
    expect(page.locator("main")).to_contain_text("暂无密钥")
    new = button(page, "新建密钥")
    expect(new).to_be_disabled()
    expect(new).to_have_attribute("title", "无编辑权限")
    screens.take(page, "密钥列表")
    page.goto(page.url.split("/keys")[0] + "/audit")
    assert lines(page).count() > 0
    codes = {t.split("\n")[0] for t in page.locator("tbody tr td:nth-child(2)").all_inner_texts()}
    print("第一页里的密钥：", codes)
    screens.take(page, "审计")
    total = page.locator(".ant-pagination-total-text")
    everyone = key.ops.get("/kms/v1/audit", page=1, size=1)["total"]
    print(
        "审计员看到：", total.inner_text() if total.count() else "没有写总数", "；全部：", everyone
    )
    assert codes - {key.code}
