from __future__ import annotations

import re
from collections.abc import Callable

import pytest
from atlas_itest.browser import PageProblems, Screens, button, pick
from atlas_itest.cluster import Cluster
from atlas_itest.walk import PHONE, Walk, quiet
from conftest import BASIC, UI, Desk
from playwright.sync_api import Page, expect

Console = Callable[..., Page]
Watch = Callable[..., PageProblems]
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


@pytest.mark.case("UIX-P02")
def test_uix_p02(
    desk: Desk, console: Console, cluster: Cluster, companies, watch: Watch, screens: Screens
) -> None:
    base = desk.config.base_url
    page = console(PAGES["企业列表"])
    watch(page, r"/systems/memory/proxy/.* 返回 50\d")
    lines = page.locator("main tbody tr.ant-table-row")
    alert = page.locator("main [role=alert]").filter(has_text="加载失败")
    unlike = []
    with cluster.stopped("atlas-memory"):
        page.goto(f"{base}{PAGES['记忆作用域']}")
        expect(alert).to_be_visible(timeout=60_000)
        said = alert.inner_text().replace("\n", " ")
        print("记忆作用域：", said)
        if "暂时不可用" not in said:
            unlike.append(f"没有说明对方系统不可用，写的是：{said}")
        expect(button(page, "重试")).to_be_visible()
        screens.take(page, "记忆服务停着")
        fine = {
            "企业列表": PAGES["企业列表"],
            "模型市场": PAGES["模型市场"],
            "企业详情": f"{UI}/tenants/{companies['jia'].id}",
        }
        for name, path in fine.items():
            page.goto(f"{base}{path}")
            quiet(page)
            expect(page.locator("h1")).to_be_visible()
            expect(alert).to_have_count(0)
            screens.take(page, f"{name}照常")
        page.goto(f"{base}{PAGES['系统参数']}?system=memory")
        expect(alert).to_be_visible(timeout=60_000)
        screens.take(page, "记忆服务的参数")
        pick(page, "系统", "报表")
        expect(lines.first).to_be_visible(timeout=20_000)
        expect(alert).to_have_count(0)
        page.goto(f"{base}{PAGES['记忆作用域']}")
        expect(alert).to_be_visible(timeout=60_000)
    button(page, "重试").click()
    expect(lines.first).to_be_visible(timeout=30_000)
    expect(alert).to_have_count(0)
    screens.take(page, "恢复以后点重试")
    assert unlike == []
