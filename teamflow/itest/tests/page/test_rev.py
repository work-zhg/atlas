from __future__ import annotations

import copy
import re
from collections.abc import Callable
from typing import Any

import pytest
from atlas_itest.browser import PageProblems, Screens, button
from atlas_itest.kit import until
from conftest import (
    DEV,
    FIRST,
    LEAD,
    PM,
    STANDARD,
    Lab,
    answers,
    decide,
    goto,
    hand_in,
    status,
)
from playwright.sync_api import Page, expect

Ui = Callable[[str, str], Page]
Watch = Callable[..., PageProblems]


def told(lab: Lab, flow: str, node: str) -> list[str]:
    rows = lab.rows(
        "SELECT content::text AS c FROM message WHERE thread_uuid = %(t)s AND role = 'user'"
        " ORDER BY id",
        "atlas",
        t=lab.node(flow, node)["session"]["thread_id"],
    )
    return [r["c"] for r in rows]


def rounds(lab: Lab, flow: str, node: str, stage: str) -> list[dict[str, Any]]:
    kept = lab.by_node("tf_review_round", flow, node)
    return [r for r in kept if r["stage"] == stage]


@pytest.mark.case("REV-P01")
def test_rev_p01(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    made = lab.setup()
    flow = lab.start(made, "退回修改")
    lab.begin(flow)
    lab.worked(flow, "n1")
    lab.submit(flow, "n1", PM, f"{FIRST}/需求.md")
    thread = lab.node(flow, "n1")["session"]["thread_id"]

    review = ui(DEV, f"/flows/{flow}/n/n1")
    watch(review)
    card = review.locator(".reviewcard")
    card.locator(".radio-card").filter(has_text="退回修改").click()
    expect(button(card, "提交结论")).to_be_disabled()
    why = "缺少异常场景，在 需求.md 里补一行「异常场景：二维码过期」，改完只回复「按意见改好了」"
    decide(review, "退回修改", why)
    expect(review.locator(".stephead")).to_contain_text("第 2 轮")

    page = ui(PM, f"/flows/{flow}/n/n1")
    watch(page)
    expect(page.locator(".stephead")).to_contain_text("第 2 轮")
    expect(page.locator(".syscard").filter(has_text="缺少异常场景")).to_be_visible()
    lab.worked(flow, "n1", 2)
    expect(answers(page).last).to_contain_text("按意见改好了", timeout=20_000)
    expect(answers(page).first).to_contain_text("需求整理好了")
    screens.take(page, "第 2 轮")
    hand_in(page)
    review.reload()
    decide(review, "同意")
    status(review, "已准出")
    review.locator(".stephead").get_by_role("button", name=re.compile("评审记录")).click()
    box = review.locator(".ant-drawer-open")
    for text in ("第 1 轮", "第 2 轮", "缺少异常场景", "需求.md", "退回", "通过"):
        expect(box).to_contain_text(text)
    screens.take(review, "评审记录")

    assert lab.node(flow, "n1")["round"] == 2
    kept = rounds(lab, flow, "n1", "exit")
    assert [(r["round"], r["status"]) for r in kept] == [(1, "rejected"), (2, "approved")]
    sessions = lab.by_node("tf_node_session", flow, "n1")
    assert [str(s["atlas_thread_id"]) for s in sessions] == [thread]
    assert any("缺少异常场景" in said for said in told(lab, flow, "n1")[1:])


@pytest.mark.case("REV-P02")
def test_rev_p02(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    made = lab.setup()
    flow = lab.start(made, "退回重做")
    lab.begin(flow)
    lab.worked(flow, "n1")
    lab.submit(flow, "n1", PM, f"{FIRST}/需求.md")
    lab.vote(flow, "n1", DEV)

    review = ui(DEV, f"/flows/{flow}/n/n2")
    watch(review)
    status(review, "准入评审中")
    decide(review, "退回重做", "需求范围不清楚")
    until(lambda: lab.node(flow, "n1")["round"] == 2, 30, 1)
    assert lab.node(flow, "n1")["status"] == "working"
    screens.take(review, "第二步等上一步重做")
    print("第二步的状态：", lab.node(flow, "n2")["status"])

    page = ui(PM, f"/flows/{flow}/n/n1")
    watch(page)
    banner = page.locator(".banner.danger")
    expect(banner).to_contain_text("被退回")
    expect(banner).to_contain_text(DEV)
    expect(banner).to_contain_text("需求范围不清楚")
    lab.worked(flow, "n1", 2)
    screens.take(page, "第一步重做")
    lab.upload(flow, f"{FIRST}/需求.md", "只做扫码登录，不做短信登录\n".encode())
    hand_in(page)
    lab.vote(flow, "n1", DEV)
    until(lambda: lab.node(flow, "n2")["status"] == "admit_review", 30, 1)
    review.reload()
    status(review, "准入评审中")
    decide(review, "同意，开始这一步")
    status(review, "进行中")
    lab.worked(flow, "n2")
    seen = lab.rows(
        "SELECT content::text AS c FROM message WHERE thread_uuid = %(t)s ORDER BY id",
        "atlas",
        t=lab.node(flow, "n2")["session"]["thread_id"],
    )
    assert "不做短信登录" in str(seen), "第二步读到的不是改过的 需求.md"

    kept = rounds(lab, flow, "n2", "admit")
    assert [r["status"] for r in kept] == ["rejected", "approved"]
    votes = lab.rows("SELECT * FROM tf_vote WHERE review_uuid = %(r)s", r=kept[0]["uuid"])
    assert len(votes) == 1
    assert votes[0]["decision"] == "reject"
    assert votes[0]["comment"] == "需求范围不清楚"
    print("退回给：", votes[0]["return_to"])
    assert votes[0]["return_to"] == "n1"


@pytest.mark.case("REV-P03")
def test_rev_p03(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    structure = copy.deepcopy(STANDARD)
    structure["roles"]["boss"] = "把关"
    structure["nodes"]["n1"]["exit"] = {"roles": ["pm", "dev", "boss"], "rule": "all"}
    made = lab.setup(structure)
    lab.assign(made.project, made.template, "boss", [LEAD])
    flows = []
    for title in ("三个人都同意", "第一个人就退回"):
        flow = lab.start(made, title)
        lab.begin(flow)
        lab.worked(flow, "n1")
        lab.submit(flow, "n1", PM, f"{FIRST}/需求.md")
        flows.append(flow)
    first, second = flows
    lab.vote(first, "n1", PM)
    lab.vote(first, "n1", DEV)
    assert lab.node(first, "n1")["status"] == "exit_review"
    boss = ui(LEAD, f"/flows/{first}/n/n1")
    watch(boss)
    card = boss.locator(".reviewcard")
    expect(card).to_contain_text(re.compile("评审人.*全"))
    expect(card.locator(".vote").filter(has_text=DEV)).to_contain_text("同意")
    expect(card.locator(".vote").filter(has_text=LEAD)).to_contain_text("还没评")
    screens.take(boss, "还差一个人")
    decide(boss, "同意")
    status(boss, "已准出")
    votes = lab.rows(
        "SELECT v.* FROM tf_vote v JOIN tf_review_round r ON r.uuid = v.review_uuid"
        " JOIN tf_process_node n ON n.uuid = r.node_uuid"
        " WHERE n.process_uuid = %(p)s AND n.node_id = 'n1'",
        p=first,
    )
    assert [v["decision"] for v in votes] == ["approve"] * 3

    def waiting(who: str) -> bool:
        todos = lab.api(who).get("/teamflow/api/v1/todos")
        return any(t["process_id"] == second for t in todos)

    assert waiting(LEAD)
    assert waiting(DEV)
    lab.vote(second, "n1", PM, "reject", comment="再补一条")
    until(lambda: not waiting(LEAD) and not waiting(DEV), 20, 1)
    goto(lab, boss, f"/flows/{second}/n/n1")
    status(boss, "进行中")
    expect(boss.locator(".reviewcard")).to_have_count(0)
    kept = rounds(lab, second, "n1", "exit")
    assert [r["status"] for r in kept] == ["rejected"]
