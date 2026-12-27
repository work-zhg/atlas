from __future__ import annotations

import copy
from collections.abc import Callable
from typing import Any

import pytest
from atlas_itest.browser import PageProblems, Screens, button, choose, dialog, toast
from conftest import DEV, PM, STANDARD, STEP_LIMIT_S, WORKER, Lab, drawer, goto
from playwright.sync_api import Page, expect

Ui = Callable[[str, str], Page]
Watch = Callable[..., PageProblems]


def values(lab: Lab, flow: str) -> dict[str, Any]:
    (kept,) = lab.rows("SELECT form_values FROM tf_process WHERE uuid = %(p)s", p=flow)
    return kept["form_values"]


@pytest.mark.case("FRM-P01")
def test_frm_p01(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    structure = copy.deepcopy(STANDARD)
    structure["form"] = {
        "fields": [
            {"key": "priority", "label": "优先级", "type": "select", "options": ["高", "低"]},
            {"key": "launch", "label": "上线日期", "type": "date"},
        ],
        "rules": [
            {"type": "required", "stage": "start", "fields": ["priority"]},
            {"type": "required", "stage": "node", "node": "n1", "fields": ["launch"]},
        ],
    }
    made = lab.setup(structure)
    page = ui(PM, f"/projects/{made.project}")
    watch(page, "/processes 返回 4", "/form 返回 422")
    button(page, "发起流程").first.click()
    box = dialog(page, "发起流程 ·")
    box.get_by_placeholder("一句话说清要做什么").fill(lab.named("带表单"))
    button(box, "发起").click()
    expect(box.locator(".ffield").filter(has_text="优先级").locator(".ferr")).to_be_visible()
    screens.take(page, "没选优先级")
    choose(page, box.locator(".ffield").filter(has_text="优先级").locator(".ant-select"), "高")
    button(box, "发起").click()
    page.wait_for_url("**/flows/*")
    flow = page.url.rsplit("/", 1)[-1]
    lab.begin(flow)
    lab.worked(flow, "n1")
    goto(lab, page, f"/flows/{flow}/n/n1")
    button(page.locator(".stephead"), "提交评审").click()
    panel = drawer(page)
    expect(panel).to_contain_text("还差：上线日期")
    expect(button(panel, "提交评审")).to_be_disabled()
    screens.take(page, "还差上线日期")
    panel.locator("input[type='date']").fill("2027-01-15")
    expect(button(panel, "提交评审")).to_be_enabled()
    button(panel, "提交评审").click()
    toast(page, "已提交评审")
    review = ui(DEV, f"/flows/{flow}/n/n1")
    watch(review, "/form 返回 422")
    expect(review.locator(".reviewcard")).to_contain_text("2027-01-15")
    screens.take(review, "评审人看到填的信息")

    goto(lab, page, f"/flows/{flow}")
    line = page.locator(".frow").filter(has_text="上线日期")
    line.locator(".fvv").click()
    page.locator(".frow.edit input[type='date']").fill("")
    button(page.locator(".frow.edit"), "保存").click()
    error = page.locator(".frow.edit .ferr")
    expect(error).to_be_visible()
    print("清空时说：", error.inner_text())
    screens.take(page, "清不掉")
    assert values(lab, flow) == {"priority": "高", "launch": "2027-01-15"}


@pytest.mark.case("FRM-P02")
def test_frm_p02(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    structure = copy.deepcopy(STANDARD)
    structure["nodes"]["n1"]["instructions"] = (
        "先用工具读一次流程表单，再用工具把表单里的「工时」改成 16，"
        "然后只回复「已填 16 小时」。改不成就回复「没有改成」，不要再试。不要写文件。"
    )
    structure["form"] = {
        "fields": [{"key": "hours", "label": "工时", "type": "number", "unit": "小时"}],
        "rules": [{"type": "editable", "stage": "node", "node": "n1", "fields": ["hours"]}],
    }
    prompt = f"{WORKER}要读表单、改表单时，用 TeamFlow 提供的工具。"
    made = lab.setup(structure, prompt, "manual")
    for agree in (True, False):
        flow = lab.start(made, "批准" if agree else "拒绝")
        lab.begin(flow)
        page = ui(PM, f"/flows/{flow}/n/n1")
        watch(page)
        card = page.locator("[class*='chat_approval__']").filter(has_text="等待你确认")
        expect(card.first).to_be_visible(timeout=STEP_LIMIT_S * 1000)
        said = card.first.inner_text()
        print("确认卡片：", said.replace("\n", " ")[:300])
        screens.take(page, "要你确认")
        assert "工时" in said
        assert "16" in said
        button(card.first, "批准执行" if agree else "拒绝").click()
        if not agree:
            sure = button(card.first, "拒绝")
            if sure.count():
                sure.click()
        lab.worked(flow, "n1")
        if agree:
            assert values(lab, flow) == {"hours": 16}
            goto(lab, page, f"/flows/{flow}")
            expect(page.locator(".frow").filter(has_text="工时")).to_contain_text("16")
            goto(lab, page, f"/flows/{flow}/trace")
            expect(page.locator(".tline")).to_contain_text("（数字员工） 改了详情：工时")
            screens.take(page, "记录里写着是数字员工改的")
        else:
            assert "hours" not in (values(lab, flow) or {})
        runs = lab.runs(flow, "n1")
        tools = lab.rows(
            "SELECT data->>'name' AS name FROM run_event WHERE run_uuid = %(r)s"
            " AND type = 'tool.started' ORDER BY seq",
            "atlas",
            r=runs[0]["uuid"],
        )
        print("用过的工具：", [t["name"] for t in tools])
