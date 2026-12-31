from __future__ import annotations

import json
import re
from collections.abc import Callable
from datetime import date, timedelta
from typing import Any

import pytest
from atlas_itest.api import Api
from atlas_itest.browser import PageProblems, Screens, button, choose, labelled, pick
from atlas_itest.config import Config
from atlas_itest.db import Database
from atlas_itest.walk import Walk, quiet
from conftest import DATABASE, PROXY, UI, USAGE, drawer, panel, shut, today, yesterday
from playwright.sync_api import Page, expect

Ui = Callable[..., Page]
Watch = Callable[..., PageProblems]
OWN_ADMIN, DUTY = "甲管理员", "平台值班员"
NO_WRITE = "无编辑权限"
SECRET = re.compile(r"password|passwd|secret|\buser(name)?\b|\bhost\b|\bport\b|jdbc:|://|\.svc")


@pytest.mark.case("DAY-P03")
def test_day_p03(ui: Ui, ops: Api, console, watch: Watch, screens: Screens) -> None:
    page = ui()
    watch(page)
    batches = ops.get(f"{PROXY}/batches", kind="daily")["data"]
    newest = batches[0]
    print("最新一批：", newest["biz_date"], newest["status"], "今天算的昨天是", yesterday())
    page.locator("main tbody tr.ant-table-row").filter(has_text=newest["biz_date"]).filter(
        has_text="每日同步"
    ).first.click()
    box = drawer(page)
    screens.take(page, "一个批次")
    lines = box.locator("tbody tr.ant-table-row")
    assert lines.count() == newest["total"]
    for text in lines.all_inner_texts():
        assert re.search(r"成功|失败|运行中|等待上游|排队中|发布中|已取消", text), text
        assert re.search(r"\d+ (秒|分)|<", text), text
    usage = lines.filter(has_text=USAGE).first
    usage.locator(".ant-table-row-expand-icon").click()
    inside = box.locator(".ant-table-expanded-row").first
    expect(inside).to_contain_text("第 1 次")
    expect(inside).to_contain_text("数据校验")
    checks = inside.locator(".ops-row").all_inner_texts()
    screens.take(page, "展开模型用量日汇总")
    print("检查结果：", [c.replace("\n", " ") for c in checks])
    assert checks
    assert all(c.strip().startswith("通过") for c in checks)
    url = page.url
    assert f"batch={newest['batch_uuid']}" in url
    shut(page)
    pick(page, "类型", "补数")
    quiet(page)
    page.wait_for_timeout(500)
    kinds = page.locator("main tbody tr.ant-table-row").all_inner_texts()
    screens.take(page, "只看补数")
    print("补数的批次", len(kinds), "行")
    assert kinds
    assert all("补数" in k and "每日同步" not in k for k in kinds)
    other = console(url.split(".com", 1)[1])
    expect(drawer(other)).to_contain_text(f"{newest['biz_date']} 每日同步")


@pytest.mark.case("SRC-P01")
def test_src_p01(ui: Ui, ops: Api, watch: Watch, screens: Screens) -> None:
    page = ui()
    watch(page)
    button(page, "数据表").click()
    box = drawer(page)
    screens.take(page, "数据表")
    tables = ops.get(f"{PROXY}/tables")["data"]
    due = ops.get(f"{PROXY}/overview")["due"]
    right = {"day": {due}, "minutes": {f"{today()}", due}}
    behind = {t["title"]: t["latest"] for t in tables if t["latest"] not in right[t["every"]]}
    print(len(tables), "张表，应该到", due, "，没到的：", behind)
    undescribed = [t["title"] for t in tables if not t["description"]]
    box.get_by_placeholder("搜索数据表").fill("用量")
    page.wait_for_timeout(500)
    found = box.locator("tbody tr.ant-table-row").all_inner_texts()
    screens.take(page, "搜用量")
    wanted = [t["title"] for t in tables if "用量" in t["title"]]
    assert len(found) == len(wanted) > 0
    assert all("用量" in t.split("\t")[0] for t in found)
    box.get_by_role("tab", name="业务库").click()
    quiet(page)
    page.wait_for_timeout(500)
    rows = box.locator(".ant-tabs-tabpane-active tbody tr.ant-table-row").all_inner_texts()
    screens.take(page, "业务库")
    assert rows
    for text in rows:
        assert re.search(r"正常|连接失败|认证失败", text), text
        assert re.search(r"\d\d:\d\d", text), text
    sources = json.dumps(ops.get(f"{PROXY}/sources"), ensure_ascii=False)
    assert SECRET.findall(sources) == []
    assert (behind, undescribed) == ({}, [])


@pytest.mark.case("BFL-P02")
def test_bfl_p02(ui: Ui, ops: Api, db: Database, watch: Watch, screens: Screens) -> None:
    (now,) = db.rows(DATABASE, "SELECT now() AS at")
    page = ui()
    watch(page, r"/pipeline/backfills 返回 422")
    button(page, "补数").click()
    form = drawer(page)
    button(form, "提交").click()
    for says in ("请选择业务日期", "请选择数据表", "请输入原因"):
        expect(form.get_by_text(says)).to_be_visible()
    screens.take(page, "什么都不填")
    picker = form.locator(".ant-picker-range input").first
    picker.click()
    cells = page.locator(".ant-picker-dropdown")
    cell = {
        name: cells.locator(f"td[title='{day:%Y-%m-%d}']").first
        for name, day in (("今天", today()), ("昨天", yesterday()))
    }
    expect(cell["今天"]).to_have_class(re.compile("ant-picker-cell-disabled"))
    screens.take(page, "今天不能选")
    due = ops.get(f"{PROXY}/overview")["due"]
    print("最晚能选到", due, "，按北京时间昨天是", yesterday())
    form.locator(".ant-drawer-title").click()

    def dates(first: date, last: date) -> None:
        for at, day in enumerate((first, last)):
            entry = form.locator(".ant-picker-range input").nth(at)
            entry.click()
            entry.fill(f"{day:%Y-%m-%d}")
            page.keyboard.press("Enter")
            page.wait_for_timeout(300)

    long_ago = yesterday() - timedelta(days=500)
    dates(long_ago, long_ago + timedelta(days=450))
    table = labelled(page, "数据表")
    if not table.count():
        table = form.locator(".ant-select").first
    choose(page, table, USAGE, USAGE)
    form.locator(".ant-drawer-title").click()
    form.locator("textarea").first.fill("集成测试：填错的补数，不会执行")
    button(form, "提交").click()
    wrong = form.locator(".ant-alert-error")
    expect(wrong).to_contain_text("单次最多补数 400 天")
    screens.take(page, "超过 400 天")
    form.locator(".ant-picker-clear").first.click(force=True)
    dates(long_ago, long_ago)
    button(form, "提交").click()
    expect(wrong).to_contain_text("上游数据缺失")
    screens.take(page, "上游没有数据")
    said = wrong.inner_text()
    print("上游缺：", said)
    assert form.locator("textarea").first.input_value().startswith("集成测试")
    added = db.rows(DATABASE, "SELECT id FROM dp_backfill WHERE created_at >= %(t)s", t=now["at"])
    assert added == []
    titles = {t["code"]: t["title"] for t in ops.get(f"{PROXY}/tables")["data"]}
    codes = [c for c in titles if re.search(rf"\b{re.escape(c)}\b", said)]
    assert any(titles[c] in said for c in codes) or not codes, f"只写了内部编码：{codes}"


@pytest.mark.case("ISO-P02")
def test_iso_p02(
    companies: Any, page_as: Callable[..., Page], watch: Watch, screens: Screens
) -> None:
    page = page_as(companies["platform"], DUTY, UI)
    watch(page)
    quiet(page)
    expect(page.locator("main tbody tr.ant-table-row").first).to_be_visible()
    refill = button(page, "补数")
    expect(refill).to_be_disabled()
    expect(refill).to_have_attribute("title", NO_WRITE)
    screens.take(page, "值班员的数据任务")
    button(page, "数据表").click()
    expect(drawer(page).locator("tbody tr.ant-table-row").first).to_be_visible()
    shut(page)
    panel(page, "异常记录")
    screens.take(page, "值班员看异常记录")
    shut(page)
    page.locator("main tbody tr.ant-table-row").first.click()
    batch = drawer(page)
    lines = batch.locator("tbody tr.ant-table-row")
    expect(lines.first).to_be_visible()
    again = batch.get_by_role("button", name="重新执行")
    hints = {(b.is_enabled(), b.get_attribute("title")) for b in again.all()}
    screens.take(page, "值班员看一个批次")
    print("重新执行：", hints)
    assert hints == {(False, NO_WRITE)}

    page = page_as(companies["jia"], OWN_ADMIN, UI)
    watch(page, r"/opscenter/api/me 返回 403")
    expect(page.get_by_text(re.compile("^未开通")).first).to_be_visible(timeout=20_000)
    screens.take(page, "甲管理员打不开")
    print("写的是：", page.get_by_text(re.compile("^未开通")).first.inner_text())
    assert not page.locator("tbody tr").count()


@pytest.mark.case("UIX-P01")
def test_uix_p01(config: Config, ui: Ui, screens: Screens) -> None:
    page = ui()
    walk = Walk(page, screens, config.base_url)
    walk.visit("数据任务", UI)
    page.locator("main tbody tr.ant-table-row").first.click()
    drawer(page)
    walk.look("批次详情")
    kept = page.url
    page.reload()
    drawer(page)
    walk.look("批次详情-刷新")
    assert page.url == kept
    shut(page)
    button(page, "数据表").click()
    box = drawer(page)
    walk.look("数据表")
    box.get_by_role("tab", name="业务库").click()
    quiet(page)
    walk.look("业务库")
    shut(page)
    button(page, "补数").click()
    drawer(page)
    walk.look("补数")
    shut(page)
    for name in ("补数记录", "异常记录"):
        panel(page, name)
        walk.look(name)
        shut(page)
    page.goto(f"{config.base_url}/opscenter-ui/tenants")
    quiet(page)
    page.goto(kept)
    drawer(page)
    page.go_back()
    quiet(page)
    back = page.url
    page.go_forward()
    drawer(page)
    walk.look("后退再前进")
    page.set_viewport_size({"width": 1280, "height": 800})
    page.goto(f"{config.base_url}{UI}")
    quiet(page)
    walk.look("数据任务-1280")
    print("走查：", *walk.wrong, sep="\n  ")
    assert back.endswith("/opscenter-ui/tenants")
    assert page.url.endswith(UI)
    assert walk.wrong == []
