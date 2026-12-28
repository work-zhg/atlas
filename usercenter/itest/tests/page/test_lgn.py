from __future__ import annotations

import re

import pytest
from atlas_itest.browser import button, field, fill_sign_in, row, row_action, toast
from atlas_itest.company import new_password
from atlas_itest.kit import Kit
from conftest import ADMIN, UC, UI, goto, sign_out
from playwright.sync_api import expect

SIGNED_OUT = (r"返回 401", r"auth/(refresh|login) 返回 403")
WRONG = "企业代码、账号或密码错误"


@pytest.mark.case("LGN-P01")
def test_lgn_p01(kit: Kit, new_context, watch, screens) -> None:
    who = kit.person("甲成员一", active=False)
    person = kit[who]
    page = new_context().new_page()
    watch(page, *SIGNED_OUT, r"directory/users.* 返回 403")
    goto(kit, page, f"{UI}/me")
    expect(page).to_have_url(re.compile("/uc-ui/login"))
    page.wait_for_load_state("networkidle")
    fill_sign_in(page, kit.company.code, person.account, person.password)
    expect(page.get_by_role("heading", name="设置新密码")).to_be_visible()
    screens.take(page, "转到改密码")

    base = kit.config.base_url
    assert page.request.get(f"{base}{UC}/auth/me").json()["must_change_password"] is True
    early = page.request.get(f"{base}{UC}/directory/users")
    assert (early.status, early.json()["code"]) == (403, "PASSWORD_CHANGE_REQUIRED")

    goto(kit, page, f"{UI}/me")
    page.wait_for_url(re.compile("/uc-ui/change-password"))
    expect(page.get_by_role("heading", name="设置新密码")).to_be_visible()
    field(page, "当前密码（临时密码）").fill(person.password)

    submit = button(page, "设置并进入")
    field(page, "新密码").fill("abc")
    for rule in ("至少 8 位", "含大写字母", "含数字"):
        expect(page.get_by_text(rule, exact=True)).to_be_visible()
    expect(submit).to_be_disabled()
    screens.take(page, "密码太简单")

    password = new_password()
    field(page, "新密码").fill(password)
    field(page, "确认新密码").fill(password)
    submit.click()
    page.wait_for_url(re.compile("/uc-ui/me$"))
    expect(page.get_by_role("heading", name="个人资料")).to_be_visible()
    assert page.request.get(f"{base}{UC}/auth/me").json()["must_change_password"] is False
    assert page.request.get(f"{base}{UC}/directory/users").status == 200

    sign_out(page)
    fill_sign_in(page, kit.company.code, person.account, person.password)
    expect(page.locator(".ant-alert")).to_contain_text(WRONG)
    screens.take(page, "临时密码不能再用")
    fill_sign_in(page, kit.company.code, person.account, password)
    expect(page.get_by_role("heading", name="个人资料")).to_be_visible()

    saved = kit.rows(
        "SELECT must_change_password, temp_expires_at, password_changed_at IS NOT NULL AS changed,"
        " password_hash = ANY(%(plain)s) AS plain FROM uc_user_credential WHERE user_uuid = %(id)s",
        id=person.id,
        plain=[password, person.password],
    )
    assert saved == [
        {"must_change_password": False, "temp_expires_at": None, "changed": True, "plain": False}
    ]
    users = kit.rows(
        "SELECT activated_at IS NOT NULL AS activated, status FROM uc_user WHERE uuid = %(id)s",
        id=person.id,
    )
    assert users == [{"activated": True, "status": "active"}]
    assert [(a["action"], a["actor"]) for a in kit.audits(person.id, "user.activate")] == [
        ("user.activate", person.id)
    ]


@pytest.mark.case("LGN-P02")
def test_lgn_p02(kit: Kit, new_context, watch, screens) -> None:
    who = kit.person("甲成员一", active=False)
    admin = kit[ADMIN]
    page = new_context().new_page()
    watch(page, *SIGNED_OUT)
    target = f"{UI}/users/{kit[who].id}"
    goto(kit, page, target)
    expect(page).to_have_url(re.compile("/uc-ui/login"))
    page.wait_for_load_state("networkidle")
    fill_sign_in(page, kit.company.code, admin.account, admin.password)
    page.wait_for_url(lambda now: "/login" not in now)
    page.wait_for_load_state("networkidle")
    screens.take(page, "登录以后")
    landed = page.url
    outside = []
    for away in ("https://example.com/", "//example.com/"):
        sign_out(page)
        goto(kit, page, f"{UI}/login?next={away}")
        fill_sign_in(page, kit.company.code, admin.account, admin.password)
        page.wait_for_url(lambda now: "/login" not in now)
        page.wait_for_load_state("networkidle")
        outside.append(page.url)
    assert all(u.startswith(f"{kit.config.base_url}{UI}/") for u in outside), outside
    assert landed == f"{kit.config.base_url}{target}", f"登录后到了 {landed}"


@pytest.mark.case("LGN-P03")
def test_lgn_p03(kit: Kit, new_context, ui, watch, screens) -> None:
    who = kit.person("甲成员一")
    person = kit[who]
    page = new_context().new_page()
    watch(page, *SIGNED_OUT)
    goto(kit, page, f"{UI}/login")
    alert = page.locator(".ant-alert")
    for left in (4, 3, 2, 1):
        fill_sign_in(page, kit.company.code, person.account, "Wrong-pass-1")
        expect(alert).to_contain_text(f"再错 {left} 次将锁定")
    fill_sign_in(page, kit.company.code, person.account, "Wrong-pass-1")
    expect(alert).to_contain_text("账号已锁定")
    screens.take(page, "第五次输错")
    fill_sign_in(page, kit.company.code, person.account, person.password)
    expect(alert).to_contain_text(re.compile(r"账号已锁定，请 \d+ 分钟后重试或联系管理员解锁"))
    screens.take(page, "正确密码也进不去")

    admin = ui(ADMIN, "/users")
    watch(admin)
    admin.get_by_placeholder("搜索姓名、账号、邮箱、手机").fill(who)
    admin.locator(".ant-segmented-item").filter(has_text="已锁定").click()
    line = row(admin, who)
    expect(line).to_contain_text("已锁定")
    screens.take(admin, "已锁定的人")
    row_action(admin, line, "解锁")
    toast(admin, f"已解锁 {who}")
    admin.locator(".ant-segmented-item").filter(has_text="全部").click()
    expect(row(admin, who)).to_contain_text("正常")

    fill_sign_in(page, kit.company.code, person.account, person.password)
    expect(page.get_by_role("heading", name="个人资料")).to_be_visible()

    row(admin, who).click()
    admin.get_by_role("tab", name="登录记录").click()
    logs = admin.locator("tbody tr.ant-table-row")
    expect(logs.first).to_contain_text("成功")
    texts = logs.all_inner_texts()
    screens.take(admin, "登录记录")
    failed = [t for t in texts if "失败" in t]
    assert len([t for t in failed if "密码错误" in t]) == 5, texts
    assert len([t for t in failed if "账号已锁定" in t]) == 1, texts
    assert all(re.search(r"\d+\.\d+\.\d+\.\d+|:", t) for t in texts)

    credential = kit.rows(
        "SELECT locked_until, failed_count FROM uc_user_credential WHERE user_uuid = %(id)s",
        id=person.id,
    )
    assert credential == [{"locked_until": None, "failed_count": 0}]
    log = kit.rows(
        "SELECT ip IS NOT NULL AS has_ip FROM uc_login_log WHERE user_uuid = %(id)s AND NOT ok",
        id=person.id,
    )
    assert log == [{"has_ip": True}] * 6
    actions = [a["action"] for a in kit.audits(person.id, "user.lock", "user.unlock")]
    assert actions == ["user.lock", "user.unlock"]


@pytest.mark.case("LGN-P04")
def test_lgn_p04(kit: Kit, new_context, watch, screens) -> None:
    person = kit[kit.person("甲成员一")]
    page = new_context().new_page()
    watch(page, *SIGNED_OUT)
    goto(kit, page, f"{UI}/login")
    expect(page.get_by_label("企业代码")).to_be_visible()
    text = page.locator("body").inner_text()
    assert kit.company.name not in text
    assert "itest-" not in text
    alert = page.locator(".ant-alert")
    fill_sign_in(page, "itest-nosuch-9", person.account, "Wrong-pass-1")
    expect(alert).to_have_text(WRONG)
    screens.take(page, "企业代码不存在")
    first = alert.inner_text()
    nobody = kit.account()
    page.reload()
    fill_sign_in(page, kit.company.code, nobody, "Wrong-pass-1")
    expect(alert).to_have_text(WRONG)
    screens.take(page, "账号不存在")
    assert alert.inner_text() == first
    log = kit.rows(
        "SELECT ok, user_uuid FROM uc_login_log WHERE account = ANY(%(a)s)"
        " AND reason IS DISTINCT FROM 'x' AND NOT ok",
        a=[person.account, nobody],
    )
    assert log == [{"ok": False, "user_uuid": None}] * 2


@pytest.mark.case("LGN-P05")
def test_lgn_p05(kit: Kit, ui, watch, screens) -> None:
    who = kit.person("甲成员一")
    first, second = ui(who, "/me"), ui(who, "/me")
    watch(first, *SIGNED_OUT)
    watch(second)
    expect(first.get_by_role("heading", name="个人资料")).to_be_visible()
    sign_out(first)
    first.go_back()
    first.wait_for_timeout(3000)
    screens.take(first, "点后退以后")
    expect(first.get_by_role("heading", name="个人资料")).to_have_count(0)
    second.reload()
    expect(second.get_by_role("heading", name="个人资料")).to_be_visible()
    sessions = kit.rows("SELECT id FROM uc_session WHERE user_uuid = %(id)s", id=kit[who].id)
    assert len(sessions) == 1
