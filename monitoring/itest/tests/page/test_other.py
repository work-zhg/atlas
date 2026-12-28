from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from atlas_itest.api import Api
from atlas_itest.browser import PageProblems, Screens, button
from atlas_itest.config import Config
from atlas_itest.walk import OUTSIDE, Walk, quiet
from conftest import PROXY, UI, Rules, drawer, shut, switch
from playwright.sync_api import Locator, Page, expect

Ui = Callable[[str], Page]
Watch = Callable[..., PageProblems]
OWN_ADMIN = "甲管理员"
DUTY, OPERATOR = "平台值班员", "监控运营员"
NO_WRITE, NO_OWNER = "无编辑权限", "需要 Owner 权限"


def alerts_of(page: Page) -> Locator:
    return page.locator("main tbody tr.ant-table-row")


@pytest.mark.case("SYS-P01")
def test_sys_p01(ui: Ui, ops: Api, watch: Watch, screens: Screens) -> None:
    page = ui("/configs")
    watch(page)
    switch(page, "系统告警")
    rows = page.locator("main tbody tr.ant-table-row")
    expect(rows.first).to_be_visible()
    screens.take(page, "系统告警")
    known = ops.get(f"{PROXY}/base-rules")["data"]
    names = [r["name"] for r in known]
    print("系统告警一共", len(names), "条：", names)
    page.get_by_placeholder("搜索规则名称").fill("服务")
    page.wait_for_timeout(400)
    assert any("服务不可用" in t for t in rows.all_inner_texts())
    page.get_by_placeholder("搜索规则名称").fill("")
    page.wait_for_timeout(400)
    for text in rows.all_inner_texts():
        assert ("严重" in text) or ("警告" in text), text
        assert ("正常" in text) or ("触发中" in text), text
    menus = page.locator("main tbody").get_by_role("button")
    assert {b.strip().replace(" ", "") for b in menus.all_inner_texts()} == {"查看"}
    rows.first.click()
    box = drawer(page)
    screens.take(page, "一条系统告警")
    for label in ("说明", "级别", "持续时间", "状态", "PromQL"):
        expect(box.get_by_text(label, exact=True).first).to_be_visible()
    assert box.locator(".ops-code").inner_text().strip()
    for name in ("编辑", "停用", "删除"):
        assert not button(box, name).count()
    shut(page)
    page.get_by_placeholder("搜索规则名称").fill("磁盘")
    page.wait_for_timeout(400)
    found = rows.all_inner_texts()
    screens.take(page, "搜磁盘")
    print("搜磁盘：", [t.split("\t")[0] for t in found])
    assert len(found) == sum("磁盘" in f"{r['name']} {r['summary']}" for r in known) > 0
    assert all("磁盘" in t for t in found)


@pytest.mark.case("ACC-P01")
def test_acc_p01(
    companies: Any,
    page_as: Callable[..., Page],
    rules: Rules,
    config: Config,
    watch: Watch,
    screens: Screens,
) -> None:
    staff = companies["platform"]
    page = page_as(staff, DUTY, f"{UI}/alerts")
    watch(page)
    quiet(page)
    alerts = page.locator("main tbody tr.ant-table-row")
    expect(alerts.first).to_be_visible()
    first = alerts.first.locator("b").first.inner_text()
    page.get_by_placeholder("搜索告警名称、对象").fill(first)
    page.wait_for_timeout(500)
    assert alerts.count() and all(first in t for t in alerts.all_inner_texts())
    quieting = button(alerts.first, "静默")
    expect(quieting).to_be_disabled()
    expect(quieting).to_have_attribute("title", NO_WRITE)
    screens.take(page, "值班员的告警列表")

    name = rules.named("看权限")
    rule = rules.api.post(f"{PROXY}/configs", {"name": name, "query": "vector(0)"})
    page = page_as(staff, OPERATOR, f"{UI}/alerts")
    watch(page)
    quiet(page)
    expect(button(alerts_of(page).first, "静默")).to_be_enabled()
    screens.take(page, "运营员的告警列表")
    page.goto(f"{config.base_url}{UI}/channels")
    quiet(page)
    for what in ("新建渠道", "编辑"):
        shown = button(page, what)
        expect(shown.first).to_be_disabled()
        expect(shown.first).to_have_attribute("title", NO_OWNER)
    button(page, "发送记录").click()
    drawer(page)
    screens.take(page, "运营员看发送记录")
    shut(page)
    page.goto(f"{config.base_url}{UI}/configs")
    quiet(page)
    expect(button(page, "新建规则")).to_be_disabled()
    line = alerts_of(page).filter(has_text=name)
    expect(line).to_be_visible()
    live = [b.inner_text().strip() for b in line.get_by_role("button").all() if b.is_enabled()]
    screens.take(page, "运营员的规则列表")
    print("规则那一行能点的：", live)
    assert not {"编辑", "停用", "启用"} & {"".join(t.split()) for t in live}
    page.goto(f"{config.base_url}{UI}/configs/edit?id={rule['config_uuid']}")
    quiet(page)
    expect(page.get_by_label("规则名称", exact=True)).to_have_value(name)
    for what in ("试运行", "发布"):
        expect(button(page, what)).to_be_disabled()
        expect(button(page, what)).to_have_attribute("title", NO_OWNER)
    screens.take(page, "运营员看一条规则")

    page = page_as(companies["jia"], OWN_ADMIN, f"{UI}/alerts")
    watch(page, r"/opscenter/api/me 返回 403")
    expect(page.get_by_text("未开通监控告警")).to_be_visible(timeout=20_000)
    screens.take(page, "甲管理员打不开")
    assert not page.locator("tbody tr").count()


@pytest.mark.case("UIX-P01")
def test_uix_p01(config: Config, ui: Ui, ops: Api, screens: Screens) -> None:
    page = ui("/alerts")
    walk = Walk(page, screens, f"{config.base_url}{UI}")
    rules = ops.get(f"{PROXY}/configs")["data"]
    pages = {
        "告警列表": "/alerts",
        "告警规则": "/configs",
        "新建规则": "/configs/edit",
        "通知渠道": "/channels",
    }
    if rules:
        pages["规则编辑"] = f"/configs/edit?id={rules[0]['config_uuid']}"
    print("已有业务规则", len(rules), "条")
    walk.all(pages)
    walk.visit("告警列表", pages["告警列表"])
    switch(page, "已恢复")
    walk.look("告警列表-已恢复")
    for state in ("已恢复", "未恢复"):
        switch(page, state)
        rows = page.locator("main tbody tr.ant-table-row")
        if rows.count():
            rows.first.click()
            drawer(page)
            walk.look(f"告警详情-{state}")
            shut(page)
    walk.visit("通知渠道", pages["通知渠道"])
    button(page, "发送记录").click()
    drawer(page)
    walk.look("发送记录")
    shut(page)
    for where, path in pages.items():
        page.goto(f"{walk.url}{path}")
        page.reload()
        quiet(page)
        if not page.url.endswith(path):
            walk.note(where, f"刷新以后到了 {page.url}")
    page.set_viewport_size({"width": 1280, "height": 800})
    walk.all({f"{where}-1280": path for where, path in pages.items()}, deep=False)
    assert page.evaluate(OUTSIDE) == []

    asked: list[str] = []
    page.goto(f"{walk.url}/configs/edit")
    quiet(page)
    page.on("dialog", lambda d: (asked.append(d.type), d.accept()))
    page.get_by_label("规则名称", exact=True).fill("改了没保存")
    page.reload()
    quiet(page)
    assert asked == ["beforeunload"]
    page.goto(f"{config.base_url}/opscenter-ui/tenants")
    quiet(page)
    page.goto(f"{walk.url}/alerts")
    quiet(page)
    expect(page.get_by_text("告警列表").first).to_be_visible()
    print("走查：", *walk.wrong, sep="\n  ")
    assert walk.wrong == []
