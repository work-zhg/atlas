from __future__ import annotations

import re
from collections.abc import Callable

import pytest
from atlas_itest.api import Api
from atlas_itest.browser import PageProblems, Screens, button, dialog
from atlas_itest.company import Company
from atlas_itest.kit import Kit
from conftest import API, UI
from playwright.sync_api import Page, expect

Ui = Callable[[str, str], Page]
Watch = Callable[..., PageProblems]
ApiAs = Callable[[Company, str], Api]


@pytest.mark.case("LNK-P04")
def test_lnk_p04(kit: Kit, ui: Ui, api_as: ApiAs, watch: Watch, screens: Screens) -> None:
    who = kit.person("甲成员一")
    page = ui(who, "/")
    watch(page)
    line = page.locator("tbody tr.ant-table-row").filter(has_text="钉钉").first
    expect(page.locator("h1").filter(has_text="我的渠道账号")).to_be_visible()
    expect(line).to_contain_text("未验证")
    menu = page.locator("aside")
    expect(menu.get_by_role("link", name="机器人")).to_have_count(0)
    expect(page.get_by_text("消息管理")).to_have_count(0)
    button(line, "验证").click()
    box = dialog(page, "验证钉钉账号")
    expect(box.locator(".ms-code")).to_have_text(re.compile(r"^\d{6}$"))
    expect(box).to_contain_text(re.compile(r"\d+ 分钟内有效"))
    screens.take(page, "验证码")
    print(box.inner_text().replace("\n", " / ")[-60:])
    box.locator(".ant-modal-close").click()
    expect(line).to_contain_text("未验证")
    assert api_as(kit.company, who).get(f"{API}/me")["manager"] is False
    assert kit.rows("SELECT 1 FROM msg_account WHERE uid = %(u)s", u=kit[who].id) == []
    assert page.url.endswith(f"{UI}/") or page.url.endswith(UI)
