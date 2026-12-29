from __future__ import annotations

import re
from collections.abc import Callable
from datetime import datetime

import pytest
from atlas_itest.api import Api
from atlas_itest.browser import PageProblems, Screens, button, choose, field, row, row_action
from atlas_itest.browser import labelled as select
from atlas_itest.walk import quiet
from conftest import (
    APP,
    EDITOR,
    KMS,
    SECRET,
    TEST_KEY,
    UI,
    TestKey,
    asked,
    drawer,
    line,
    more,
    opened_text,
)
from playwright.sync_api import Locator, Page, expect

Ui = Callable[[str], Page]
UiAs = Callable[[str, str], Page]
Watch = Callable[..., PageProblems]
ONLY_LOWER = "只支持小写字母、数字、点和连字符"


def fill_new(form: Locator, code: str, purpose: str) -> None:
    field(form, "密钥编码").fill(code)
    field(form, "用途").fill(purpose)
    form.get_by_role("combobox", name="应用编码").fill(APP)
    form.page.wait_for_timeout(300)
    field(form, "用途").click()


@pytest.mark.case("KEY-P01")
def test_key_p01(
    ui: Ui, ops: Api, find_key: Callable[[], TestKey | None], watch: Watch, screens: Screens
) -> None:
    if find_key():
        pytest.skip(f"{TEST_KEY} 今天已经建过，密钥删不掉")
    page = ui("/keys")
    watch(page, rf"{KMS}/keys 返回 409")
    button(page, "新建密钥").click()
    form = drawer(page, "新建密钥")
    fill_new(form, TEST_KEY.upper(), "页面集成测试用，测完停用")
    expect(form).to_contain_text(ONLY_LOWER)
    screens.take(page, "大写编码")
    fill_new(form, TEST_KEY, "页面集成测试用，测完停用")
    expect(form).not_to_contain_text(ONLY_LOWER)
    button(form, "创建").click()
    expect(page.locator("h1")).to_contain_text(TEST_KEY)
    expect(page).to_have_url(re.compile(rf"{UI}/keys/[0-9a-f-]{{36}}"))
    expect(line(page, "v1")).to_contain_text("主版本")
    screens.take(page, "建好以后")
    page.get_by_role("tab", name="基本信息").click()
    info = page.locator(".ant-tabs-tabpane-active")
    expect(info).to_contain_text(re.compile(r"下次轮换\D*20\d\d-\d\d-\d\d"))
    screens.take(page, "基本信息")

    key = find_key()
    assert key
    sealed = key.encrypt()
    assert sealed.status == 200 and SECRET not in sealed.body["ciphertext"]
    assert opened_text(key.decrypt(sealed.body["ciphertext"])) == SECRET

    page.goto(page.url.split("/keys/")[0] + "/keys")
    quiet(page)
    button(page, "新建密钥").click()
    form = drawer(page, "新建密钥")
    fill_new(form, TEST_KEY, "再建一把一样的")
    button(form, "创建").click()
    refused = form.locator(".ant-alert-error").or_(page.locator(".ant-message-error")).first
    expect(refused).to_contain_text("已存在")
    screens.take(page, "编码重复")
    assert field(form, "密钥编码").input_value() == TEST_KEY
    assert field(form, "用途").input_value() == "再建一把一样的"
    again = {"code": TEST_KEY, "purpose": "x", "callers": {APP: ["encrypt"]}}
    assert ops.refusal("POST", f"{KMS}/keys", again) == (409, "KEY_EXISTS")

    me = ops.get("/uc/api/v1/auth/me")["user"]["id"]
    rows = key.rows(
        "SELECT status, primary_version, created_by_uuid::text AS by FROM kms_key"
        " WHERE code = %(c)s",
        c=TEST_KEY,
    )
    assert rows == [{"status": "enabled", "primary_version": 1, "by": me}]
    assert key.rows("SELECT state FROM kms_key_version WHERE key_uuid = %(k)s") == [
        {"state": "primary"}
    ]
    grants = key.rows(
        "SELECT caller_code, operation FROM kms_grant WHERE key_uuid = %(k)s ORDER BY operation"
    )
    assert grants == [{"caller_code": APP, "operation": op} for op in ("decrypt", "encrypt")]
    made_by = key.rows(
        "SELECT actor_uid::text AS by, outcome FROM kms_audit_event"
        " WHERE key_uuid = %(k)s AND action = 'key_create'"
    )
    assert made_by == [{"by": me, "outcome": "ok"}]


@pytest.mark.case("KEY-P02")
def test_key_p02(ui_as: UiAs, key: TestKey, watch: Watch, screens: Screens) -> None:
    key.allow({APP: ["encrypt", "decrypt", "rewrap"]})
    before = key.now()
    old, new = before["primary_version"], before["primary_version"] + 1
    sealed = key.encrypt().body["ciphertext"]
    page = ui_as(EDITOR, f"/keys/{key.id}")
    watch(page)
    button(page, "轮换").click()
    box = asked(page, f"轮换「{key.code}」？")
    expect(box).to_contain_text(f"生成新的主版本 v{new}，历史数据仍可解密")
    screens.take(page, "轮换之前")
    button(box, "轮换").click()
    expect(line(page, f"v{new}")).to_contain_text("主版本")
    expect(line(page, f"v{old}")).to_contain_text("可解密")
    screens.take(page, "轮换以后")
    after = key.now()
    assert after["primary_version"] == new
    assert datetime.fromisoformat(after["next_rotation"]) >= datetime.fromisoformat(
        before["next_rotation"]
    )
    assert opened_text(key.decrypt(sealed)) == SECRET
    assert key.encrypt().body["version"] == new
    moved = key.call("rewrap", {"ciphertext": sealed})
    assert (moved.status, moved.body["version"], moved.body["rewrapped"]) == (200, new, True)
    assert moved.body["ciphertext"] != sealed
    assert opened_text(key.decrypt(moved.body["ciphertext"])) == SECRET
    states = key.rows(
        "SELECT version, state FROM kms_key_version WHERE key_uuid = %(k)s"
        " AND version >= %(v)s ORDER BY version",
        v=old,
    )
    assert states == [
        {"version": old, "state": "enabled"},
        {"version": new, "state": "primary"},
    ]
    assert [(a["version"], a["outcome"]) for a in key.audits("key_rotate")] == [(new, "ok")]
    key.allow({APP: ["encrypt", "decrypt"]})


@pytest.mark.case("KEY-P03")
def test_key_p03(ui: Ui, key: TestKey, watch: Watch, screens: Screens) -> None:
    sealed = key.encrypt().body["ciphertext"]
    page = ui(f"/keys/{key.id}")
    watch(page)
    more(page, "停用")
    box = asked(page, f"停用「{key.code}」？")
    expect(box).to_contain_text(APP)
    stop = button(box, "停用")
    expect(stop).to_be_disabled()
    screens.take(page, "没输入编码")
    typed = box.get_by_label("确认编码")
    typed.fill(f"{key.code}x")
    expect(stop).to_be_disabled()
    typed.fill(key.code)
    expect(stop).to_be_enabled()
    stop.click()
    expect(page.locator("main .ant-tag").filter(has_text="停用").first).to_be_visible()
    expect(button(page, "启用")).to_be_visible()
    expect(button(page, "轮换")).to_have_count(0)
    screens.take(page, "停用以后")
    refused = [key.encrypt(), key.decrypt(sealed)]
    print("停用期间：", [(r.status, r.code, r.message) for r in refused])
    assert [(r.status, r.code) for r in refused] == [(403, "KEY_DISABLED")] * 2
    assert all("停用" in r.message for r in refused)
    button(page, "启用").click()
    expect(button(page, "轮换")).to_be_visible()
    screens.take(page, "重新启用")
    assert key.encrypt().status == 200
    assert opened_text(key.decrypt(sealed)) == SECRET
    wrong = key.ops.refusal("POST", f"{KMS}/keys/{key.id}/disable", {"confirm": "别的"})
    assert wrong == (422, "CONFIRM_MISMATCH")
    assert key.rows("SELECT status FROM kms_key WHERE key_uuid = %(k)s") == [{"status": "enabled"}]
    assert len(key.audits("key_status")) == 2
    denied = [a["reason"] for a in key.audits("encrypt", "decrypt") if a["outcome"] == "denied"]
    assert denied == ["key_disabled"] * 2


@pytest.mark.case("KEY-P04")
def test_key_p04(ui: Ui, key: TestKey, watch: Watch, screens: Screens) -> None:
    old = key.now()["purpose"]
    new = f"页面集成测试用，{datetime.now():%H%M%S} 改过"
    page = ui("/keys")
    watch(page)
    box = page.get_by_placeholder("搜索密钥编码、用途、应用")
    for text in (key.code, old, APP):
        box.fill(text)
        expect(row(page, key.code)).to_have_count(1)
    screens.take(page, "按应用搜索")
    box.fill("")
    key.does("disable", {"confirm": key.code})
    page.reload()
    quiet(page)
    choose(page, select(page, "状态"), "停用")
    page.wait_for_timeout(500)
    lines = page.locator("tbody tr.ant-table-row")
    codes = lines.locator("b").all_inner_texts()
    screens.take(page, "只看停用的")
    states = {k["code"]: k["status"] for k in key.ops.get(f"{KMS}/keys")["items"]}
    assert sorted(codes) == sorted(c for c, s in states.items() if s == "disabled")
    assert key.code in codes
    key.does("enable")
    page.reload()
    quiet(page)
    row_action(page, row(page, key.code), "编辑")
    form = drawer(page, "编辑密钥")
    expect(field(form, "密钥编码")).to_be_disabled()
    field(form, "用途").fill(new)
    screens.take(page, "编辑")
    button(form, "保存").click()
    expect(row(page, key.code)).to_contain_text(new)
    row(page, key.code).click()
    expect(page.locator("h1")).to_contain_text(key.code)
    page.get_by_role("tab", name="基本信息").click()
    expect(page.locator(".ant-tabs-tabpane-active")).to_contain_text(new)
    screens.take(page, "详情里的用途")
    saved = key.rows("SELECT code, purpose FROM kms_key WHERE key_uuid = %(k)s")
    assert saved == [{"code": key.code, "purpose": new}]
    (changed,) = key.audits("key_update")
    assert changed["params"] == {"purpose": {"from": old, "to": new}}
