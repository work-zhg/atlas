from __future__ import annotations

from collections.abc import Callable

import pytest
from atlas_itest.browser import PageProblems, Screens, button, row, row_action, toast
from atlas_itest.config import Config
from atlas_itest.walk import quiet
from conftest import UI, Rules
from playwright.sync_api import Page, expect

Ui = Callable[[str], Page]
Watch = Callable[..., PageProblems]
NEVER = "value > 999999999"


def errors(page: Page) -> list[str]:
    shown = page.locator(".ant-form-item-explain-error, .ant-form-item-explain, [class*='wrong']")
    return [t.strip() for t in shown.all_inner_texts() if t.strip()]


def publish(page: Page) -> str:
    button(page, "发布").click()
    note = page.locator(".ant-message-notice").last
    expect(note).to_be_visible(timeout=20_000)
    said = note.inner_text().strip()
    expect(page.locator(".ant-message-notice")).to_have_count(0, timeout=15_000)
    return said


@pytest.mark.case("RUL-P04")
def test_rul_p04(rules: Rules, config: Config, ui: Ui, watch: Watch, screens: Screens) -> None:
    first, second = rules.named("规则没填全"), rules.named("同名的规则")
    page = ui("/configs/edit")
    page.on("dialog", lambda d: d.accept())
    watch(page, r"/monitoring/configs(/[0-9a-f-]+/publish)?\S* 返回 4\d\d")
    sql = page.locator(".ant-segmented-item").filter(has_text="业务数据（SQL）")
    sql_closed = "ant-segmented-item-disabled" in (sql.get_attribute("class") or "")
    print("SQL 数据来源", "没配，不能选" if sql_closed else "已配置，可以选")
    if sql_closed:
        expect(
            sql.locator("[title='未配置数据源']").or_(sql.get_by_title("未配置数据源"))
        ).to_have_count(1)
    page.locator(".ant-segmented-item").filter(has_text="系统指标（PromQL）").click()
    query = page.get_by_label("查询语句", exact=True)
    query.fill("vector(0)")
    button(page, "保存草稿").click()
    page.wait_for_timeout(1500)
    screens.take(page, "没填名称")
    said = " ".join(errors(page) + page.locator(".ant-message-notice").all_inner_texts())
    assert "请输入规则名称" in said, said
    assert rules.rows(first) == []

    page.get_by_label("规则名称", exact=True).fill(first)
    value = page.get_by_label("数值字段", exact=True)
    named = value.input_value()
    page.get_by_role("button", name="删除数值字段").click()
    expect(value).to_have_count(0)
    print("没有数值字段、没写条件：", publish(page), errors(page))
    screens.take(page, "没有数值字段和触发条件")
    missing = errors(page)
    assert len(missing) >= 2, missing
    assert rules.rows(first)[0]["live_version"] is None

    button(page, "添加数值字段").click()
    page.get_by_label("数值字段", exact=True).fill(named or "value")
    page.get_by_label("条件名称", exact=True).fill("永远不会触发")
    expression = page.get_by_label("表达式", exact=True)
    expression.fill("no_such_field > 1")
    wrong = page.locator(".ant-form-item").filter(has=expression)
    explained = wrong.locator(".ant-form-item-explain-error")
    expect(explained.filter(has_text="no_such_field")).to_be_visible()
    print("没有的字段：", explained.last.inner_text())
    screens.take(page, "没有的字段")

    expression.fill(NEVER.replace("value", named or "value"))
    expect(explained.filter(has_text="no_such_field")).to_have_count(0)
    told = publish(page)
    print("没选渠道：", told, errors(page))
    screens.take(page, "没选通知渠道")
    assert any("请选择通知渠道" in e for e in [told, *errors(page)])
    assert page.get_by_label("规则名称", exact=True).input_value() == first
    assert query.input_value() == "vector(0)"

    page.goto(f"{config.base_url}{UI}/configs/edit")
    quiet(page)
    page.get_by_label("规则名称", exact=True).fill(second)
    query.fill("vector(1)")
    button(page, "保存草稿").click()
    toast(page, "草稿已保存")
    page.wait_for_url("**/configs/edit?id=*")
    quiet(page)
    expect(page.locator(".ant-message-notice")).to_have_count(0, timeout=15_000)
    page.get_by_label("规则名称", exact=True).fill(first)
    button(page, "保存草稿").click()
    page.wait_for_timeout(1500)
    same = " ".join(errors(page) + page.locator(".ant-message-notice").all_inner_texts())
    screens.take(page, "同名")
    print("同名：", same)
    assert "已存在" in same
    assert page.get_by_label("规则名称", exact=True).input_value() == first
    assert query.input_value() == "vector(1)"

    assert rules.releases() == []
    (kept,) = rules.rows(first)
    assert (kept["state"], kept["live_version"]) == ("draft", None)
    page.goto(f"{config.base_url}{UI}/configs")
    quiet(page)
    page.get_by_placeholder("搜索规则名称").fill(rules.mark)
    page.wait_for_timeout(800)
    quiet(page)
    screens.take(page, "列表里的两条草稿")
    for name in (first, second):
        line = row(page, name)
        expect(line).to_contain_text("草稿")
        row_action(page, line, "删除")
        button(page.get_by_role("dialog").last, "删除").click()
        toast(page, "已删除")
        expect(line).to_have_count(0)
    assert rules.rows(first) + rules.rows(second) == []
