from __future__ import annotations

import re
from collections.abc import Callable

import pytest
from atlas_itest.api import Api
from atlas_itest.browser import PageProblems, Screens, button, dialog, toast
from conftest import API, FIRST, LEAD, SECOND, UI, Lab, chip, goto, part, rename, saved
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


def release(page: Page, version: int) -> None:
    saved(page)
    button(page, f"发布 v{version}").click()
    button(dialog(page, f"发布 v{version}"), "发布").click()
    toast(page, f"已发布 v{version}")


@pytest.mark.case("MKT-P02")
def test_mkt_p02(
    lab: Lab,
    ops: Api,
    ui: Ui,
    console: Callable[..., Page],
    watch: Watch,
    screens: Screens,
) -> None:
    team, name = lab.team("拷贝"), lab.named("市场模板")
    page = console(f"{UI}/market")
    watch(page)
    button(page, "新建模板").click()
    box = dialog(page, "新建市场模板")
    box.locator("input").first.fill(name)
    button(box, "新建").click()
    page.wait_for_url(re.compile(r"/market/[0-9a-f-]{36}/edit$"))
    made = page.url.split("/")[-2]
    try:
        nodes = page.locator(".fnode")
        page.get_by_role("button", name=re.compile("^角色")).click()
        box = dialog(page, "模板角色")
        for role in ("产品", "开发"):
            if box.locator(f"input[value='{role}']").count():
                continue
            box.get_by_placeholder(re.compile("新角色")).fill(role)
            button(box, "添加").click()
        button(box, "完成").click()
        nodes.first.click()
        rename(page, FIRST)
        chip(page, "谁来做", "产品")
        chip(page, "准出评审", "开发")
        part(page, "工作说明").locator("textarea").fill("写一个文件 需求.md")
        button(page, "添加步骤").click()
        rename(page, SECOND)
        chip(page, "谁来做", "开发")
        chip(page, "准出评审", "产品")
        part(page, "工作说明").locator("textarea").fill("写一个文件 方案.md")
        release(page, 1)
        screens.take(page, "发布第一版")
        user = ui(LEAD, f"/projects/{lab.project(team)}")
        watch(user, rf"/market/{made} 返回 404")
        user.get_by_text("流程市场", exact=True).first.click()
        user.get_by_text(name, exact=True).click()
        user.wait_for_url(re.compile(r"/market/[0-9a-f-]{36}$"))
        expect(user.locator(".fnode")).to_have_count(2)
        expect(button(user, "下架")).to_have_count(0)
        expect(button(user, "编辑")).to_have_count(0)
        screens.take(user, "团队管理员看得到")
        user.get_by_role("button", name=re.compile("^拷贝到")).click()
        toast(user, "已拷贝为")
        user.wait_for_url(re.compile(r"/team/templates/[0-9a-f-]{36}$"))
        copied = user.url.rsplit("/", 1)[-1]
        nodes.first.click()
        rename(page, "需求评估")
        release(page, 2)
        screens.take(page, "发布第二版")
        goto(lab, user, f"/market/{made}")
        expect(user.locator(".fnode").first).to_contain_text("需求评估")
        expect(user.locator("main")).to_contain_text("v2")
        screens.take(user, "市场里是第二版")
        goto(lab, user, f"/team/templates/{copied}")
        expect(user.locator(".fnode").first).to_contain_text(FIRST)
        expect(user.locator(".edtop")).to_contain_text("拷贝自流程市场 v1")
        screens.take(user, "拷贝的还是第一版")
        page.goto(f"{lab.config.base_url}{UI}/market/{made}")
        expect(page.locator("main")).to_contain_text("1 次拷贝")
        button(page, "下架").click()
        expect(button(page, "上架")).to_be_visible()
        screens.take(page, "下架以后")
        goto(lab, user, "/market")
        expect(user.get_by_text("流程市场").first).to_be_visible()
        user.wait_for_timeout(1500)
        expect(user.get_by_text(name, exact=True)).to_have_count(0)
        screens.take(user, "市场里没有了")
        goto(lab, user, f"/market/{made}")
        expect(user.get_by_text("市场模板不存在").first).to_be_visible()
        goto(lab, user, f"/team/templates/{copied}")
        button(user, "发布 v1").click()
        button(dialog(user, "发布 v1"), "发布").click()
        toast(user, "已发布 v1")
        screens.take(user, "拷贝的照常能发布")
    finally:
        kept = ops.get(f"{API}/market/{made}")
        if kept["status"] == "listed":
            ops.post(f"{API}/market/{made}/listing", {"listed": False})
    (kept,) = lab.rows("SELECT * FROM tf_market_template WHERE uuid = %(m)s", m=made)
    assert (kept["status"], kept["latest_version"]) == ("unlisted", 2)
    versions = lab.rows(
        "SELECT * FROM tf_market_version WHERE market_template_uuid = %(m)s", m=made
    )
    assert len(versions) == 2
