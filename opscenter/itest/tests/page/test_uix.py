from __future__ import annotations

import re
from collections.abc import Callable

import pytest
from atlas_itest.browser import Screens
from atlas_itest.walk import PHONE, Walk, quiet
from conftest import BASIC, UI, Desk
from playwright.sync_api import Page

Console = Callable[..., Page]
PAGES = {
    "企业列表": f"{UI}/tenants",
    "自助注册": f"{UI}/signup",
    "开通模板": f"{UI}/template",
    "模型市场": "/modelgateway-ops-ui/market",
    "技能市场": "/skill-ops-ui/market",
    "沙箱模板": "/atlas-ops-ui/templates",
    "记忆作用域": "/memory-ops-ui/scopes",
    "数据任务": "/dataplatform-ops-ui/runs",
    "应用管理": "/usercenter-ops-ui/apps",
    "系统参数": f"{UI}/params",
    "系统任务": f"{UI}/jobs",
    "操作审计": f"{UI}/audit",
}


def menu(page: Page) -> tuple[list[str], str, str]:
    tops = page.locator("header nav a, header nav button").all_inner_texts()
    side = page.locator("aside a, nav[aria-label*='菜单'] a").all_inner_texts()
    now = page.locator("aside [aria-current], aside a[class*='on']").all_inner_texts()
    return [t.strip() for t in tops], "|".join(t.strip() for t in side), "|".join(now).strip()


@pytest.mark.case("UIX-P01")
def test_uix_p01(desk: Desk, console: Console, screens: Screens) -> None:
    company = desk.open("看页面", *BASIC)
    apps = desk.api.get("/opscenter/api/systems/usercenter/proxy/apps")
    app = next(a["id"] for a in apps if a["code"] == "atlas")
    page = console(PAGES["企业列表"])
    walk = Walk(page, screens, desk.config.base_url)
    more = {
        "企业详情": f"{UI}/tenants/{company.id}",
        "应用详情": f"/usercenter-ops-ui/apps/{app}",
    }
    walk.all(PAGES | more)
    print("宽屏：", *walk.wrong, sep="\n  ")
    page.goto(f"{desk.config.base_url}{PAGES['企业列表']}")
    quiet(page)
    tops, _, _ = menu(page)
    odd = []
    for name in ("模型市场", "沙箱模板", "企业列表"):
        page.goto(f"{desk.config.base_url}{PAGES[name]}")
        quiet(page)
        now_tops, side, chosen = menu(page)
        print(name, now_tops, side, chosen)
        if now_tops != tops or name not in side:
            odd.append((name, now_tops, side))
    page.set_viewport_size(PHONE)
    small = Walk(page, screens, desk.config.base_url)
    for where, path in (PAGES | more).items():
        small.visit(f"手机-{where}", path)
    print("手机宽度：", *small.wrong, sep="\n  ")
    slow = [w for w in walk.wrong if re.search(r"用了 [\d.]+ 秒", w)]
    print("慢的：", slow)
    assert (odd, walk.wrong, small.wrong) == ([], [], [])
