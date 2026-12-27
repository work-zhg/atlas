from __future__ import annotations

import re
from collections.abc import Callable

import pytest
from atlas_itest.browser import PageProblems, Screens, button, dialog, toast
from conftest import API, LEAD, Lab, goto
from playwright.sync_api import Page, expect

Ui = Callable[[str, str], Page]
Watch = Callable[..., PageProblems]


@pytest.mark.case("MKT-P01")
def test_mkt_p01(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    team = lab.team("拷贝")
    page = ui(LEAD, f"/projects/{lab.project(team)}")
    watch(page)
    page.get_by_text("流程市场", exact=True).first.click()
    listed = lab.api(LEAD).get(f"{API}/market")["items"]
    source, title = listed[0], listed[0]["name"]
    category = page.locator("aside").get_by_text(re.compile(f"^{source['category_name']}"))
    category.first.click()
    expect(page.get_by_text(title, exact=True)).to_be_visible()
    others = [m["name"] for m in listed if m["category_name"] != source["category_name"]]
    for name in others[:3]:
        expect(page.get_by_text(name, exact=True)).to_have_count(0)
    screens.take(page, "按分类筛选")
    page.get_by_text(title, exact=True).click()
    page.wait_for_url(re.compile(r"/market/[0-9a-f-]{36}$"))
    before = lab.api(LEAD).get(f"{API}/market/{source['id']}")
    for node in before["structure"]["nodes"].values():
        expect(page.locator(".fnode").filter(has_text=node["name"]).first).to_be_visible()
    for role in before["structure"]["roles"].values():
        expect(page.get_by_text(role).first).to_be_visible()
    screens.take(page, "每一步和角色")
    page.get_by_role("button", name=re.compile("^拷贝到")).click()
    toast(page, "已拷贝为")
    page.wait_for_url(re.compile(r"/team/templates/[0-9a-f-]{36}$"))
    copied = page.url.rsplit("/", 1)[-1]
    expect(page.locator(".edtop")).to_contain_text(f"拷贝自流程市场 v{source['latest_version']}")
    name = page.locator(".inspector .fld").filter(has_text="名称").locator("input").first
    name.fill(f"改过的一步 {lab.mark}")
    expect(page.locator(".edtop")).to_contain_text("已自动保存", timeout=15_000)
    button(page, "发布 v1").click()
    box = dialog(page, "发布 v1")
    button(box, "发布").click()
    toast(page, "已发布 v1")
    screens.take(page, "改名以后发布")
    after = lab.api(LEAD).get(f"{API}/market/{source['id']}")
    assert after["structure"] == before["structure"]
    (kept,) = lab.rows("SELECT * FROM tf_flow_template WHERE uuid = %(t)s", t=copied)
    assert kept["origin_market_version"] == source["latest_version"]
    copies = lab.rows("SELECT * FROM tf_market_copy WHERE team_uuid = %(t)s", t=team)
    assert [str(c["copied_by"]) for c in copies] == [lab[LEAD].id]
    goto(lab, page, "/team/templates")
    expect(page.get_by_text("拷贝自流程市场").first).to_be_visible()
