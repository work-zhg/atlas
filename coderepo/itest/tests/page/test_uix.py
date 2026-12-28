from __future__ import annotations

import os
import re
from collections.abc import Callable

import pytest
from atlas_itest.api import Api
from atlas_itest.browser import PageProblems, Screens, dialog, row
from atlas_itest.company import Company
from atlas_itest.walk import OUTSIDE, quiet
from conftest import ADMIN, API, UI, Lab, goto, member_url
from playwright.sync_api import Page, expect

Ui = Callable[[str, str], Page]
Watch = Callable[..., PageProblems]


def check(page: Page, shown: dict[str, str]) -> None:
    for who, text in shown.items():
        page.get_by_placeholder(re.compile("搜索姓名")).fill(who)
        expect(row(page, who)).to_contain_text(text)


@pytest.mark.case("UIX-P01")
def test_uix_p01(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    one, two = (lab.person(n) for n in ("第一台的人", "第二台的人"))
    repos = [host.repo(lab.slug("a")) for host in lab.hosts]
    first, second = (
        lab.connect(host, what) for host, what in zip(lab.hosts, ("第一台", "第二台"), strict=True)
    )
    names = []
    for instance, who in ((first, one), (second, two)):
        base = lab.at(instance, f"/members/{lab[who].id}/account")
        names.append(lab.admin.post(base, {"username": None})["username"])
    at = f"/i/{first['instance_uuid']}"
    project = next(
        p["id"]
        for p in lab.admin.get(lab.at(first, "/projects"), q=repos[0])["items"]
        if p["path"] == repos[0]
    )
    page = ui(ADMIN, f"{at}/projects")
    watch(page)
    pages = {
        "项目列表": (f"{at}/projects", repos[0]),
        "项目成员": (f"{at}/projects/projects/{project}", repos[0]),
        "成员列表": (f"{at}/members", ADMIN),
        "成员详情": (member_url(lab, first, one), names[0]),
    }
    for name, (path, text) in pages.items():
        goto(lab, page, path)
        expect(page.get_by_text(text).first).to_be_visible(timeout=30_000)
        page.reload()
        expect(page.get_by_text(text).first).to_be_visible(timeout=30_000)
        assert path in page.url
        expect(page.get_by_title("切换实例")).to_contain_text(first["name"])
        screens.take(page, name)
    page.get_by_title("切换实例").click()
    menu = page.locator(".ant-dropdown:not(.ant-dropdown-hidden)").last
    menu.get_by_role("menuitem", name="当前实例设置").click()
    expect(dialog(page, "实例设置")).to_contain_text(first["base_url"])
    screens.take(page, "实例设置")
    page.keyboard.press("Escape")
    goto(lab, page, f"{at}/members")
    shown = {one: f"@{names[0]}", two: "未关联"}
    check(page, shown)
    page.get_by_title("切换实例").click()
    menu.get_by_role("menuitem", name=second["name"]).click()
    expect(page.get_by_title("切换实例")).to_contain_text(second["name"])
    page.get_by_role("link", name="成员").click()
    check(page, {one: "未关联", two: f"@{names[1]}"})
    screens.take(page, "换到第二台")
    page.set_viewport_size({"width": 1280, "height": 800})
    crowded = {}
    for name, (path, _) in pages.items():
        goto(lab, page, path)
        quiet(page)
        crowded[name] = page.evaluate(OUTSIDE)
        screens.take(page, f"1280 宽-{name}")
    assert not any(crowded.values()), crowded


@pytest.mark.case("UIX-P02")
def test_uix_p02(
    lab: Lab,
    companies,
    api_as: Callable[[Company, str], Api],
    page_as: Callable[[Company, str, str], Page],
    screens: Screens,
) -> None:
    other = companies[os.environ.get("ITEST_EMPTY_COMPANY", "yi")]
    who = next(iter(other.people))
    instance = lab.connect(lab.hosts[0])
    page = page_as(other, who, f"{UI}/")
    expect(page.get_by_text("还没有接入代码托管实例")).to_be_visible()
    screens.take(page, "还没有实例")
    can = page.get_by_role("button", name="接入实例").count()
    said = page.locator("main").inner_text()
    page.goto(f"{lab.config.base_url}{UI}/i/{instance['instance_uuid']}/projects")
    expect(page.get_by_text("没有这个实例")).to_be_visible()
    screens.take(page, "别的企业的实例")
    page.get_by_role("link", name="回到首页").click()
    expect(page.get_by_text("还没有接入代码托管实例")).to_be_visible()
    theirs = api_as(other, who)
    assert theirs.get(f"{API}/instances") == []
    assert theirs.status("GET", lab.at(instance)) == 404
    assert can or ("用户中心" in said and "给自己加" in said), said
