from __future__ import annotations

import re
import time

import pytest
from atlas_itest.browser import PageProblems, sign_in_page
from atlas_itest.kit import Kit
from atlas_itest.walk import OUTSIDE, PHONE
from conftest import ADMIN, UI, goto
from playwright.sync_api import Page, expect

PAGES = {
    "/org": "组织架构",
    "/users": "人员",
    "/digital": "数字员工",
    "/perm/roles": "角色",
    "/perm/positions": "岗位",
    "/perm/data": "数据",
    "/perm/grants": "授权",
    "/me": "个人资料",
}
LIMIT_S = 5


def settle(page: Page, heading: str) -> None:
    expect(page.locator("h1").filter(has_text=heading)).to_be_attached(timeout=30_000)
    expect(page.locator(".ant-spin-spinning, .ant-skeleton-active")).to_have_count(
        0, timeout=30_000
    )


@pytest.mark.case("UIX-P01")
def test_uix_p01(kit: Kit, new_context, screens) -> None:
    research = kit.dept("研发部")
    one = kit.person("甲成员一", {"atlas": "ATLAS_MEMBER"}, research)
    admin = kit[ADMIN]
    base = kit.config.base_url
    page = sign_in_page(new_context(), f"{base}{UI}/org", kit.company.code, admin)
    settle(page, "组织架构")
    seen = PageProblems(page)
    wrong: list[str] = []
    for path, heading in PAGES.items():
        started = time.monotonic()
        goto(kit, page, f"{UI}{path}")
        settle(page, heading)
        spent = time.monotonic() - started
        if spent > LIMIT_S:
            wrong.append(f"{heading} 用了 {spent:.1f} 秒")
        screens.take(page, heading)
        wrong += [f"{heading}：{p}" for p in seen.take()]
    goto(kit, page, f"{UI}/users/{kit[one].id}")
    settle(page, one)
    for name in ("基本信息", "权限", "登录记录", "可访问的应用"):
        page.get_by_role("tab", name=name).click()
        expect(page.locator(".ant-spin-spinning, .ant-skeleton-active")).to_have_count(0)
        screens.take(page, f"人员详情-{name}")
        wrong += [f"人员详情 {name}：{p}" for p in seen.take()]
    for path, heading, box, word in (
        ("/users", "人员", "搜索姓名、账号、邮箱、手机", one),
        ("/digital", "数字员工", "搜索名称、账号", "通用助手"),
        ("/perm/data", "数据", "搜索数据名称或 Id", "通用助手"),
    ):
        goto(kit, page, f"{UI}{path}")
        settle(page, heading)
        table = page.locator(".ant-table-wrapper").last
        lines = table.locator("tbody tr.ant-table-row")
        before = lines.count()
        page.get_by_placeholder(box).fill(word)
        expect(lines.filter(has_not_text=word)).to_have_count(0)
        expect(lines.first).to_contain_text(word)
        page.get_by_placeholder(box).fill("")
        expect(lines).to_have_count(before)
        following = table.locator(".ant-pagination-item-2")
        if following.count():
            first = lines.first.inner_text()
            following.click()
            expect(lines.first).not_to_have_text(first)
        wrong += [f"{heading} 搜索翻页：{p}" for p in seen.take()]

    phone = sign_in_page(
        new_context(PHONE, has_touch=True, is_mobile=True),
        f"{base}{UI}/org",
        kit.company.code,
        admin,
    )
    for path, heading in PAGES.items():
        goto(kit, phone, f"{UI}{path}")
        settle(phone, heading)
        screens.take(phone, f"手机-{heading}")
        wrong += [f"手机 {heading}：{p}" for p in phone.evaluate(OUTSIDE)]
    assert wrong == []


@pytest.mark.case("UIX-P02")
def test_uix_p02(kit: Kit, companies, page_as, screens) -> None:
    company = companies["yi"]
    page = page_as(company, "乙管理员", f"{UI}/org")
    settle(page, "组织架构")
    seen = PageProblems(page)
    empties: dict[str, str] = {}
    for path, heading in list(PAGES.items())[:7]:
        goto(kit, page, f"{UI}{path}")
        settle(page, heading)
        screens.take(page, heading)
        empties[heading] = " / ".join(page.locator(".ant-empty").all_inner_texts())
    print(empties)
    assert seen.take() == []
    assert "新建一个" in empties["岗位"]
    vague = {k: v for k, v in empties.items() if v and re.fullmatch(r"(暂无数据( / )?)+", v)}
    assert vague == {}, "只写了暂无数据，没说怎么建"


@pytest.mark.case("UIX-P03")
def test_uix_p03(kit: Kit, ui, screens) -> None:
    expected = {
        "UC_USER_ADMIN": {"组织架构", "人员", "数字员工", "角色", "岗位", "授权", "个人资料"},
        "UC_AUDITOR": {"组织架构", "人员", "数字员工", "授权", "数据", "个人资料"},
        "": {"个人资料"},
    }
    wrong = []
    for role, menus in expected.items():
        who = kit.person(role or "甲成员一", {"用户中心": role} if role else None)
        page = ui(who, "/me")
        settle(page, "个人资料")
        shown: set[str] = set()
        tops = page.get_by_role("navigation", name="一级菜单").get_by_role("link")
        for n in range(tops.count()):
            tops.nth(n).click()
            expect(tops.nth(n)).to_have_attribute("aria-current", "page")
            shown |= set(page.locator("aside a").all_inner_texts())
        if shown != menus:
            wrong.append(f"{role or '没有角色'} 看到的菜单是 {sorted(shown)}")
        screens.take(page, f"菜单-{role or '没有角色'}")
        if role == "UC_USER_ADMIN":
            goto(kit, page, f"{UI}/perm/roles")
            settle(page, "角色")
            if page.get_by_role("button", name="新建角色").count():
                wrong.append("用户管理员看到了新建角色")
        if role == "UC_AUDITOR":
            for path, heading in PAGES.items():
                if heading not in menus or path == "/me":
                    continue
                goto(kit, page, f"{UI}{path}")
                settle(page, heading)
                found = page.locator("main button").filter(
                    has_text=re.compile("^(新建|编辑|删除|授予|调入|停用)")
                )
                wrong += [f"审计员在{heading}看到 {t}" for t in found.all_inner_texts()]
                screens.take(page, f"审计员-{heading}")
        if not role:
            goto(kit, page, f"{UI}/users")
            page.wait_for_load_state("networkidle")
            page.wait_for_timeout(1500)
            screens.take(page, "直接输入人员的地址")
            text = page.locator("body").inner_text()
            assert kit.mark not in text.replace(who, ""), "看到了别人的信息"
            if not re.search("没有.*权限|无权", text):
                wrong.append(f"直接打开人员，没有说明没有权限，停在 {page.url}")
    assert wrong == []
