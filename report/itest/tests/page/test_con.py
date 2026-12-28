from __future__ import annotations

import re
import time
from collections.abc import Callable

import pytest
from atlas_itest.browser import (
    PageProblems,
    Screens,
    button,
    choose,
    dialog,
    field,
    menu_item,
    row,
    toast,
)
from atlas_itest.walk import quiet
from conftest import API, MANAGER, Lab, card
from playwright.sync_api import Locator, Page, expect
from warehouse import DATABASE, HOST, Warehouse

Ui = Callable[[str, str], Page]
Watch = Callable[..., PageProblems]
TABLES = ["half_orders", "orders", "second_orders", "slow_orders", "wide"]
WRONG = "demo_wrong_password"
READABLE = """
SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname = 'public' AND c.relkind IN ('r', 'v')
"""


def fill(page: Page, name: str, account: str, password: str) -> Locator:
    button(page, "新建数据源").click()
    box = dialog(page, "新建数据源")
    values = {"名称": name, "地址": HOST, "端口": "5432", "数据库": DATABASE, "用户名": account}
    for label, value in values.items():
        field(box, label).fill(value)
    field(box, "密码").fill(password)
    return box


def check(box: Locator, says: str) -> Locator:
    button(box, "测试连接").click()
    said = box.locator(".ant-alert")
    expect(said).to_contain_text(says, timeout=30_000)
    said.scroll_into_view_if_needed()
    return said


def more(page: Page, line: Locator) -> None:
    line.get_by_role("button", name="更多操作").click()
    page.wait_for_timeout(400)


@pytest.mark.case("CON-P01")
def test_con_p01(lab: Lab, ui: Ui, watch: Watch, screens: Screens, warehouse: Warehouse) -> None:
    boss = lab.person("甲报表管理员", MANAGER)
    page = ui(boss, "/connections")
    watch(page)
    name = lab.named("测试库")
    box = fill(page, name, "reader", WRONG)
    choose(page, box.locator(".ant-select").first, "PostgreSQL", "")
    with page.expect_response(lambda r: r.url.endswith("/connections/test")) as got:
        said = check(box, "连接失败")
    assert (got.value.status, got.value.json()["failure"]) == (200, "auth_failed")
    expect(said).to_contain_text("账号或密码错误")
    expect(field(box, "名称")).to_have_value(name)
    expect(field(box, "用户名")).to_have_value("reader")
    expect(field(box, "地址")).to_have_value(HOST)
    screens.take(page, "密码不对")
    field(box, "密码").fill(warehouse.passwords["reader"])
    with page.expect_response(lambda r: r.url.endswith("/connections/test")) as got:
        check(box, "连接成功")
    report = got.value.json()
    assert "PostgreSQL 16" in report["version"]
    assert report["tables"] == warehouse.number(READABLE)
    screens.take(page, "连接成功")
    with page.expect_response(
        lambda r: r.url.endswith("/connections") and r.request.method == "POST"
    ) as got:
        button(box, "保存").click()
    toast(page, "已保存")
    made = got.value.json()["connection"]
    lab.sources.append((boss, made["conn_uuid"]))
    assert got.value.status == 201
    assert warehouse.passwords["reader"] not in got.value.text()
    assert not any("password" in key for key in made)
    line = row(page, name)
    expect(line).to_have_count(1)
    for text in ("PostgreSQL", "自建", "正常"):
        expect(line).to_contain_text(text)
    screens.take(page, "列表")
    line.get_by_text(name, exact=True).click()
    shown = dialog(page, name)
    expect(shown).to_contain_text("PostgreSQL 16")
    for table in TABLES:
        expect(row(shown, re.compile(f"^{table}"))).to_have_count(1)
    screens.take(page, "版本和几张表")
    page.keyboard.press("Escape")
    expect(shown).to_be_hidden()
    more(page, line)
    menu_item(page, "编辑").click()
    box = dialog(page, "编辑数据源")
    secret = field(box, "密码")
    expect(secret).to_have_value("")
    expect(secret).to_have_attribute("placeholder", "留空则不修改")
    field(box, "描述").fill("集成测试用的数据库")
    screens.take(page, "编辑")
    button(box, "保存").click()
    toast(page, "已保存")
    expect(row(page, name)).to_contain_text("集成测试用的数据库")
    more(page, line)
    menu_item(page, "编辑").click()
    box = dialog(page, "编辑数据源")
    expect(field(box, "密码")).to_have_value("")
    check(box, "连接成功")
    screens.take(page, "没改密码再测试")
    (kept,) = lab.rows("SELECT * FROM rp_connection WHERE conn_uuid = %(c)s", c=made["conn_uuid"])
    assert (kept["kind"], kept["source"], kept["status"]) == ("postgresql", "own", "ok")
    assert kept["password_kms"]
    assert warehouse.passwords["reader"] not in kept["password_kms"]


@pytest.mark.case("CON-P02")
def test_con_p02(lab: Lab, ui: Ui, watch: Watch, screens: Screens, warehouse: Warehouse) -> None:
    boss = lab.person("甲报表管理员", MANAGER)
    page = ui(boss, "/connections")
    watch(page)
    name = lab.named("能写的库")
    box = fill(page, name, "writer", warehouse.passwords["writer"])
    said = check(box, "连接成功")
    expect(said).to_contain_text("账号「writer」有写权限，建议使用只读账号")
    screens.take(page, "提醒有写权限")
    button(box, "保存").click()
    toast(page, "已保存")
    line = row(page, name)
    expect(line).to_contain_text("正常")
    line.get_by_text(name, exact=True).click()
    expect(dialog(page, name)).to_contain_text("有写权限")
    screens.take(page, "详情")
    (kept,) = lab.rows(
        "SELECT conn_uuid::text AS id, writable FROM rp_connection WHERE name = %(n)s", n=name
    )
    lab.sources.append((boss, kept["id"]))
    assert kept["writable"] is True


@pytest.mark.case("CON-P03")
def test_con_p03(lab: Lab, ui: Ui, watch: Watch, screens: Screens, warehouse: Warehouse) -> None:
    boss, maker = lab.person("甲报表管理员", MANAGER), lab.person("甲分析员")
    source = lab.connect(boss, "会停的库", warehouse.passwords["reader"])
    ours = lab.dataset(
        boss, "订单", table="orders", conn=source["conn_uuid"], time_field="order_date"
    )
    other = lab.dataset(boss, "表更新")
    charts = [lab.chart(ours, "按大区", dims=("region",)), lab.chart(other, "平台的")]
    board = lab.board(maker, "两个来源", charts)
    page = ui(maker, f"/dashboards/{board['dashboard_uuid']}")
    watch(page)
    lines = "tbody tr.ant-table-row"
    expect(card(page, "按大区").locator(lines)).to_have_count(4, timeout=20_000)
    listed = ui(boss, "/connections")
    watch(listed, r"/connections/.+/test 返回 422")
    with warehouse.stopped():
        began = time.monotonic()
        button(page, "刷新数据").click()
        broken = card(page, "按大区")
        expect(broken).to_contain_text("数据源连接失败", timeout=40_000)
        took = time.monotonic() - began
        expect(broken).to_contain_text(f"数据源「{source['name']}」连接失败")
        expect(card(page, "平台的").locator(lines)).not_to_have_count(0)
        screens.take(page, "图上写着连不上")
        listed.reload()
        expect(row(listed, source["name"])).to_contain_text("连接失败")
        screens.take(listed, "列表写着连接失败")
    with listed.expect_response(re.compile(r"/connections/.+/test$")) as got:
        button(row(listed, source["name"]), "测试连接").click()
    listed.wait_for_timeout(500)
    screens.take(listed, "恢复以后点测试连接")
    said = listed.locator(".ant-message-notice").all_inner_texts()
    unlike = [] if got.value.ok else [f"点「测试连接」返回 {got.value.status}，页面说 {said}"]
    button(page, "刷新数据").click()
    expect(card(page, "按大区").locator(lines)).to_have_count(4, timeout=20_000)
    screens.take(page, "图出来了")
    listed.reload()
    expect(row(listed, source["name"])).to_have_count(1)
    if "正常" not in row(listed, source["name"]).inner_text():
        unlike.append("图已经能查出来了，列表里还写着连接失败")
        screens.take(listed, "图好了列表还是失败")
        more(listed, row(listed, source["name"]))
        menu_item(listed, "编辑").click()
        box = dialog(listed, "编辑数据源")
        check(box, "连接成功")
        button(box, "保存").click()
        toast(listed, "已保存")
        listed.reload()
        expect(row(listed, source["name"])).to_have_count(1)
        if "正常" not in row(listed, source["name"]).inner_text():
            unlike.append("在编辑里测试成功再保存，列表里还是连接失败")
    screens.take(listed, "恢复以后的列表")
    (kept,) = lab.rows("SELECT * FROM rp_connection WHERE conn_uuid = %(c)s", c=source["conn_uuid"])
    if (kept["status"], kept["status_reason"]) != ("ok", None):
        unlike.append(f"库里还是 {kept['status']}：{kept['status_reason']}")
    print(f"停库以后点刷新，{took:.1f} 秒写出连接失败")
    assert unlike == []


@pytest.mark.case("CON-P04")
def test_con_p04(lab: Lab, ui: Ui, watch: Watch, screens: Screens, warehouse: Warehouse) -> None:
    boss = lab.person("甲报表管理员", MANAGER)
    api = lab.api(boss)
    source = lab.connect(boss, "要删的库", warehouse.passwords["reader"])
    conn = source["conn_uuid"]
    ours = lab.dataset(boss, "订单", table="orders", conn=conn, time_field="order_date")
    page = ui(boss, "/connections")
    watch(page)
    line = row(page, source["name"])
    more(page, line)
    remove = menu_item(page, re.compile("^删除"))
    expect(remove).to_have_attribute("aria-disabled", "true")
    expect(remove).to_have_attribute("title", "已被数据集使用，无法删除")
    screens.take(page, "有数据集在用")
    assert api.refusal("DELETE", f"{API}/connections/{conn}") == (409, "CONNECTION_IN_USE")
    api.delete(f"{API}/datasets/{ours['dataset_uuid']}")
    page.reload()
    quiet(page)
    more(page, line)
    menu_item(page, re.compile("^删除")).click()
    box = page.locator(".ant-modal-confirm").last
    expect(box).to_contain_text("仅删除连接信息，不影响数据库中的数据")
    screens.take(page, "确认删除")
    with page.expect_response(lambda r: r.request.method == "DELETE") as got:
        button(box, "删除").click()
    toast(page, "已删除")
    assert got.value.status == 204
    expect(line).to_have_count(0)
    assert lab.rows("SELECT id FROM rp_connection WHERE conn_uuid = %(c)s", c=conn) == []
    assert warehouse.sql("SELECT count(*) FROM orders") == [["10000"]]
    assert warehouse.sql("SELECT count(*) FROM wide") == [["300"]]
