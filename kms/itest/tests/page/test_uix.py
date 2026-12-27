from __future__ import annotations

import re
from collections.abc import Callable
from datetime import datetime

import pytest
from atlas_itest.api import Api
from atlas_itest.browser import PageProblems, Screens, button, field, toast
from atlas_itest.config import Config
from atlas_itest.db import Database
from atlas_itest.walk import Walk, quiet
from conftest import DATABASE, KMS, UI, drawer, more, shut
from playwright.sync_api import Page, Route, expect

Ui = Callable[[str], Page]
Watch = Callable[..., PageProblems]
BUSY_TEXT = "系统忙不过来了，请稍后再试"
DOWN = {"code": "INTERNAL", "message": BUSY_TEXT}


@pytest.mark.case("UIX-P01")
def test_uix_p01(config: Config, ui: Ui, key: dict[str, str], screens: Screens) -> None:
    page = ui("/keys")
    page.context.grant_permissions(["clipboard-read", "clipboard-write"])
    walk = Walk(page, screens, f"{config.base_url}{UI}")
    pages = {"密钥列表": "/keys", "密钥详情": f"/keys/{key['id']}", "审计": "/audit"}
    walk.all(pages)
    for where, path in pages.items():
        page.goto(f"{walk.url}{path}")
        page.reload()
        quiet(page)
        if not page.url.endswith(path):
            walk.note(where, f"刷新以后到了 {page.url}")
        walk.look(f"{where}-刷新")
    page.locator("tbody tr.ant-table-row").first.click()
    detail = page.locator(".ant-drawer-open").last
    expect(detail).to_contain_text("请求 ID")
    page.wait_for_timeout(600)
    walk.look("审计-一条记录")
    shut(page)
    walk.visit("密钥列表", "/keys")
    for name in ("根密钥", "参数设置"):
        more(page, name)
        drawer(page, name)
        walk.look(name)
        shut(page)
    walk.visit("密钥详情", pages["密钥详情"])
    button(page, "接入示例").click()
    sample = drawer(page, "接入示例")
    expect(sample.locator("pre")).to_contain_text(key["code"])
    button(sample, "复制").click()
    toast(page, "已复制")
    copied = page.evaluate("() => navigator.clipboard.readText()")
    assert copied.strip() == sample.locator("pre").inner_text().strip()
    walk.look("接入示例")
    shut(page)
    page.set_viewport_size({"width": 1280, "height": 800})
    walk.all({f"{where}-1280": path for where, path in pages.items()}, deep=False)
    print("走查：", *walk.wrong, sep="\n  ")
    assert walk.wrong == []


@pytest.mark.case("UIX-P02")
def test_uix_p02(ui: Ui, ops: Api, db: Database, watch: Watch, screens: Screens) -> None:
    code, purpose = f"itest.never{datetime.now():%H%M%S}", "接口出错的时候填的用途"
    page = ui("/keys")
    watch(page, "/kms/v1/(keys|audit).* 返回 500")

    def broken(route: Route) -> None:
        if route.request.method == "POST" or "/audit?" in route.request.url:
            route.fulfill(status=500, json=DOWN)
        else:
            route.continue_()

    routed = re.compile(rf"{KMS}/(keys|audit)(\?.*)?$")
    page.route(routed, broken)
    button(page, "新建密钥").click()
    form = drawer(page, "新建密钥")
    field(form, "密钥编码").fill(code)
    field(form, "用途").fill(purpose)
    form.get_by_role("combobox", name="应用编码").fill("itest")
    page.wait_for_timeout(300)
    field(form, "用途").click()
    button(form, "创建").click()
    refused = form.locator(".ant-alert-error").or_(page.locator(".ant-message-error")).first
    expect(refused).to_be_visible()
    screens.take(page, "新建出错")
    said = refused.inner_text()
    kept = (field(form, "密钥编码").input_value(), field(form, "用途").input_value())
    assert kept == (code, purpose)
    page.goto(f"{page.url.split(UI)[0]}{UI}/audit")
    wrong = page.locator("main .ant-table-placeholder")
    expect(wrong).to_contain_text("加载失败", timeout=20_000)
    screens.take(page, "审计出错")
    audit_said = wrong.inner_text()
    print("新建：", said, "；审计：", audit_said)
    assert not page.get_by_text("该时间范围内没有审计记录").count()
    page.unroute(routed)
    button(page, "重试").click()
    quiet(page)
    expect(page.locator("tbody tr.ant-table-row").first).to_be_visible()
    rows = db.rows(DATABASE, "SELECT id FROM kms_key WHERE code = %(c)s", c=code)
    assert rows == []
    assert all(BUSY_TEXT in text for text in (said, audit_said))
