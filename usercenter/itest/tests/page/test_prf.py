from __future__ import annotations

import re

import pytest
from atlas_itest.browser import button, dialog, field, toast
from atlas_itest.company import new_password
from atlas_itest.kit import Kit
from conftest import detail
from playwright.sync_api import expect


@pytest.mark.case("PRF-P01")
def test_prf_p01(kit: Kit, ui, watch, screens) -> None:
    one, two = kit.person("甲成员一", phone="13900000001"), kit.person("甲成员二")
    page = ui(one, "/me")
    watch(page, r"PATCH .*/me 返回 409")
    expect(detail(page, "部门")).to_have_text(kit.company.name)
    expect(detail(page, "直属上级")).to_be_visible()
    for name in ("姓名", "部门"):
        expect(page.locator(".ant-form-item-label").get_by_text(name, exact=True)).to_have_count(0)
    phone, email = field(page, "手机"), field(page, "邮箱")
    phone.fill("13900000002")
    button(page, "保存").click()
    toast(page, "已保存")
    page.reload()
    expect(phone).to_have_value("13900000002")
    screens.take(page, "改好手机")
    phone.fill("12345")
    button(page, "保存").click()
    expect(page.get_by_text("11 位手机号")).to_be_visible()
    screens.take(page, "手机号不对")
    phone.fill("13900000002")
    email.fill(f"{kit[two].account}@example.com")
    button(page, "保存").click()
    toast(page, "邮箱已被其他用户使用")

    users = kit.rows("SELECT phone, email FROM uc_user WHERE uuid=%(i)s", i=kit[one].id)
    assert users == [{"phone": "13900000002", "email": f"{kit[one].account}@example.com"}]
    audits = kit.audits(kit[one].id, "user.update_self")
    assert len(audits) == 1
    assert "13900000002" not in audits[0]["detail"]
    assert re.search(r"\*", audits[0]["detail"]), audits


@pytest.mark.case("PRF-P02")
def test_prf_p02(kit: Kit, ui, watch, screens) -> None:
    who = kit.person("甲成员一")
    person = kit[who]
    before = kit.rows(
        "SELECT password_changed_at AS t FROM uc_user_credential WHERE user_uuid=%(i)s", i=person.id
    )
    first, second = ui(who, "/me"), ui(who, "/me")
    watch(first, r"auth/password 返回 4\d\d")
    watch(second, r"返回 401", r"auth/refresh 返回 403")
    button(first, "修改密码").click()
    box = dialog(first, "修改密码")
    password = new_password()
    old, new, again = field(box, "当前密码"), field(box, "新密码"), field(box, "确认新密码")
    submit = button(box, "修改密码")
    old.fill("Wrong-pass-1")
    new.fill(password)
    again.fill(password)
    submit.click()
    expect(box.locator(".ant-alert")).to_contain_text("当前密码错误")
    screens.take(first, "当前密码填错")
    old.fill(person.password)
    new.fill(person.password)
    again.fill(person.password)
    same = box.get_by_text("与当前密码不同")
    expect(same).to_be_visible()
    expect(submit).to_be_disabled()
    screens.take(first, "和当前一样")
    new.fill(password)
    again.fill(password)
    submit.click()
    toast(first, "密码已修改")
    first.reload()
    expect(first.get_by_role("heading", name="个人资料")).to_be_visible()
    second.reload()
    expect(second).to_have_url(re.compile("/uc-ui/login"))
    screens.take(second, "另一个浏览器退出了")

    assert len(kit.rows("SELECT id FROM uc_session WHERE user_uuid=%(i)s", i=person.id)) == 1
    after = kit.rows(
        "SELECT password_changed_at AS t, must_change_password AS must"
        " FROM uc_user_credential WHERE user_uuid=%(i)s",
        i=person.id,
    )
    assert after[0]["t"] > before[0]["t"]
    assert after[0]["must"] is False
