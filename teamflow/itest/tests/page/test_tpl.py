from __future__ import annotations

import copy
import re
from collections.abc import Callable

import pytest
from atlas_itest.browser import PageProblems, Screens, button, dialog, toast
from conftest import ADMIN, DEV, FIRST, LEAD, PM, STANDARD, VIEWER, Lab, goto, step
from playwright.sync_api import Locator, Page, expect

Ui = Callable[[str, str], Page]
Watch = Callable[..., PageProblems]


def part(page: Page, label: str) -> Locator:
    title = page.locator(".label").get_by_text(label, exact=True)
    return page.locator(".inspector .fld").filter(has=title)


def chip(page: Page, label: str, role: str) -> None:
    tag = part(page, label).locator(".ant-tag-checkable").filter(has_text=role)
    if "ant-tag-checkable-checked" not in (tag.get_attribute("class") or ""):
        tag.click()


def rename(page: Page, name: str) -> None:
    part(page, "名称").locator("input").fill(name)


def saved(page: Page) -> None:
    expect(page.locator(".edtop")).to_contain_text("已自动保存", timeout=15_000)


@pytest.mark.case("TPL-P01")
def test_tpl_p01(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    team = lab.team("编排")
    page = ui(LEAD, f"/projects/{lab.project(team)}")
    watch(page)
    expect(page.locator("header button.row").first).to_contain_text(lab.named("编排"))
    goto(lab, page, "/team/templates")
    button(page, "空白新建").click()
    box = dialog(page, "空白新建流程模板")
    name = lab.named("自己编的")
    box.locator("input").fill(name)
    button(box, "新建").click()
    page.wait_for_url(re.compile(r"/team/templates/[0-9a-f-]{36}$"))
    each = page.url.rsplit("/", 1)[-1]
    nodes = page.locator(".fnode")
    expect(nodes).to_have_count(1)
    page.get_by_role("button", name=re.compile("^角色")).click()
    box = dialog(page, "模板角色")
    for role in ("产品", "开发"):
        if box.locator(f"input[value='{role}']").count():
            continue
        box.get_by_placeholder(re.compile("新角色")).fill(role)
        button(box, "添加").click()
    screens.take(page, "两个角色")
    button(box, "完成").click()
    nodes.first.click()
    rename(page, FIRST)
    chip(page, "谁来做", "产品")
    chip(page, "准出评审", "开发")
    saved(page)
    expect(nodes.first).to_contain_text(FIRST)
    expect(nodes.first).to_contain_text("产品 做")
    expect(nodes.first).to_contain_text("准出 开发")
    button(page, "添加步骤").click()
    expect(nodes).to_have_count(2)
    rename(page, "编码")
    chip(page, "谁来做", "开发")
    chip(page, "准出评审", "产品")
    button(page, "添加同时进行的步骤").click()
    expect(nodes).to_have_count(3)
    tracks = page.locator(".par .track")
    expect(tracks).to_have_count(2)
    rename(page, "测试/用例")
    expect(part(page, "名称")).to_contain_text("名称里不能有 /")
    screens.take(page, "名称里有斜杠")
    rename(page, "测试用例")
    chip(page, "准出评审", "产品")
    nodes.first.click()
    button(page, "发布 v1").click()
    box = dialog(page, "发布 v1")
    expect(box).to_contain_text(re.compile(r"还有 \d+ 个问题没解决"))
    expect(button(box, "发布")).to_be_disabled()
    screens.take(page, "发布不了")
    button(box, "取消").click()
    problem = page.locator(".inspector .banner.danger").filter(has_text="测试用例").first
    print("问题：", page.locator(".inspector .banner").all_inner_texts())
    problem.click()
    expect(page.locator(".inspector h2")).to_contain_text("测试用例")
    chip(page, "谁来做", "开发")
    for each_name in (FIRST, "编码", "测试用例"):
        nodes.filter(has_text=each_name).click()
        expect(page.locator(".inspector h2")).to_contain_text(each_name)
        part(page, "工作说明").locator("textarea").fill("写一个文件")
    saved(page)
    button(page, "发布 v1").click()
    box = dialog(page, "发布 v1")
    box.get_by_placeholder(re.compile("这一版改了什么")).fill(f"第一版 {lab.mark}")
    button(box, "发布").click()
    toast(page, "已发布 v1")
    screens.take(page, "已发布")
    (kept,) = lab.rows("SELECT * FROM tf_flow_template WHERE uuid = %(t)s", t=each)
    assert (kept["latest_version_no"], kept["status"]) == (1, "active")
    (version,) = lab.rows(
        "SELECT * FROM tf_flow_template_version WHERE template_uuid = %(t)s", t=each
    )
    assert (version["version_no"], str(version["published_by"])) == (1, lab[LEAD].id)


@pytest.mark.case("TPL-P02")
def test_tpl_p02(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    made = lab.setup()
    old = lab.start(made, "用第一版")
    page = ui(LEAD, f"/team/templates/{made.template}")
    watch(page)
    nodes = page.locator(".fnode")
    expect(nodes).to_have_count(2)
    nodes.first.click()
    rename(page, "需求梳理")
    nodes.nth(1).click()
    button(page, "添加步骤").click()
    rename(page, "复盘")
    chip(page, "谁来做", "产品")
    chip(page, "准出评审", "开发")
    part(page, "工作说明").locator("textarea").fill("写一个文件 复盘.md")
    saved(page)
    button(page, "发布 v2").click()
    button(dialog(page, "发布 v2"), "发布").click()
    toast(page, "已发布 v2")
    starter = ui(PM, f"/flows/{old}")
    watch(starter)
    boxes = starter.locator(".fnode")
    expect(boxes).to_have_count(2)
    expect(boxes.first).to_contain_text(FIRST)
    expect(starter.get_by_text(re.compile(r" v1\b")).first).to_be_visible()
    screens.take(starter, "先发起的还是第一版")
    new = lab.start(made, "用第二版")
    goto(lab, starter, f"/flows/{new}")
    expect(boxes).to_have_count(3)
    expect(boxes.first).to_contain_text("需求梳理")
    expect(starter.get_by_text(re.compile(r" v2\b")).first).to_be_visible()
    screens.take(starter, "后发起的是第二版")
    versions = {
        v["version_no"]: v["uuid"]
        for v in lab.rows(
            "SELECT * FROM tf_flow_template_version WHERE template_uuid = %(t)s", t=made.template
        )
    }
    for flow, number, count in ((old, 1, 2), (new, 2, 3)):
        (kept,) = lab.rows("SELECT * FROM tf_process WHERE uuid = %(p)s", p=flow)
        assert kept["template_version_uuid"] == versions[number]
        assert len(lab.table("tf_process_node", flow)) == count


@pytest.mark.case("TPL-P03")
def test_tpl_p03(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    team = lab.team("两人同改", **{PM: "WRITE", DEV: "WRITE", VIEWER: "READ", ADMIN: "OWNER"})
    structure = copy.deepcopy(STANDARD)
    structure["nodes"]["n2"] = step("开发方案", "dev", ["pm"], "写方案.md")
    template = lab.template(team, structure)
    first = ui(LEAD, f"/team/templates/{template}")
    second = ui(ADMIN, f"/team/templates/{template}")
    watch(first)
    watch(second, "/draft 返回 409")
    for page in (first, second):
        expect(page.locator(".fnode")).to_have_count(2)
        expect(page.locator(".fnode").first).to_contain_text(FIRST)
    first.locator(".fnode").first.click()
    rename(first, "先改的名称")
    saved(first)
    second.locator(".fnode").nth(1).click()
    rename(second, "后改的名称")
    failed = second.locator(".edtop").get_by_text("保存失败，点这里重试")
    expect(failed).to_be_visible(timeout=15_000)
    failed.hover()
    tip = second.locator(".ant-tooltip:not(.ant-tooltip-hidden)").last
    expect(tip).to_be_visible()
    print("提示：", tip.inner_text())
    screens.take(second, "后改的人看到的")
    (kept,) = lab.rows(
        "SELECT * FROM tf_flow_template_draft WHERE template_uuid = %(t)s", t=template
    )
    assert str(kept["editor"]) == lab[LEAD].id
    assert "先改的名称" in str(kept["structure"])
    assert "后改的名称" not in str(kept["structure"])
    assert re.search("改过|刷新", tip.inner_text()), tip.inner_text()
