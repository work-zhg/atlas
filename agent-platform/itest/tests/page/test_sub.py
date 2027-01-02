from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

import pytest
from atlas_itest.browser import PageProblems, Screens, button
from atlas_itest.kit import until
from conftest import MEMBER, WORKER, Agent, Chat, Lab, new_chat
from playwright.sync_api import Page, expect

Ui = Callable[[str, str], Page]
Watch = Callable[..., PageProblems]
ENDED = ("succeeded", "failed", "cancelled", "interrupted")
CHIEF = f"{WORKER}要交给协作智能体的事，用委派工具派给它，自己不做。"


def team(
    lab: Lab,
    prompt: str,
    tools: list[str],
    mode: str = "auto",
    names: tuple[str, ...] = ("协作助手",),
) -> Agent:
    helpers = [
        {"name": name, "description": "处理交办的事", **lab.spec(prompt, tools)} for name in names
    ]
    return lab.agent("主管", CHIEF, ["task"], mode=mode, subagents=helpers)


def children(lab: Lab, root: str) -> list[dict[str, Any]]:
    return lab.rows(
        "SELECT r.*, r.run_uuid::text AS uuid FROM run r"
        " WHERE root_run_uuid = %(r)s AND depth > 0 ORDER BY r.id",
        r=root,
    )


@pytest.mark.case("SUB-P01")
def test_sub_p01(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    chief = team(lab, "无论交办什么，只回复「结论：没问题」。", [])
    chat = new_chat(lab, ui, MEMBER, chief)
    page = chat.page
    watch(page)
    chat.send("派一个任务给协作智能体，任务是「查合同」。拿到结论以后只回复「查完了」")
    cards = page.locator("details[class*='subagent']")
    expect(cards).to_have_count(1, timeout=180_000)
    until(lambda: chat.stop_button.count() == 0, 300, 2)
    expect(cards.first).to_contain_text("已完成")
    if cards.first.get_attribute("open") is None:
        cards.first.locator("summary").click()
    expect(cards.first).to_contain_text("委派任务")
    expect(cards.first).to_contain_text("查合同")
    expect(cards.first).to_contain_text("没问题")
    expect(chat.answers.last).to_contain_text("查完了")
    screens.take(page, "派一个任务")
    (run,) = lab.runs(chat.thread)
    assert (run["status"], run["depth"]) == ("succeeded", 0)
    (sub,) = children(lab, run["uuid"])
    assert (sub["status"], sub["depth"]) == ("succeeded", 1)
    assert str(sub["parent_run_uuid"]) == run["uuid"]
    kept = lab.rows("SELECT * FROM thread WHERE parent_thread_uuid = %(t)s", t=chat.thread)
    assert len(kept) == 1
    assert kept[0]["subagent_name"]
    heard = str([m["content"] for m in lab.messages(str(kept[0]["thread_uuid"]))])
    assert "查合同" in heard
    assert "只回复「查完了」" not in heard


def agree(lab: Lab, chat: Chat, limit_s: float = 420) -> None:
    waiting = chat.approvals.filter(has_text="等待你确认")

    def over() -> bool:
        if waiting.count():
            print("批准：", waiting.first.inner_text()[:80].replace("\n", " "))
            button(waiting.first, "批准执行").click()
            chat.page.wait_for_timeout(3000)
        runs = lab.runs(chat.thread)
        return bool(runs) and all(r["status"] in ENDED for r in runs)

    until(over, limit_s, 2)


@pytest.mark.case("SUB-P02")
def test_sub_p02(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    names = ("一号助手", "二号助手", "三号助手")
    chief = team(lab, "只回复交办内容里的那个字，不说别的。", [], names=names)
    chat = new_chat(lab, ui, MEMBER, chief)
    page = chat.page
    watch(page)
    chat.send(
        "在同一次回复里同时派三个任务：给一号助手「说：甲」，给二号助手「说：乙」，"
        "给三号助手「说：丙」。三个都回来以后，按顺序把三个结果连起来回复"
    )
    cards = page.locator("details[class*='subagent']")
    expect(cards).to_have_count(3, timeout=180_000)
    screens.take(page, "三张卡片")
    agree(lab, chat)
    expect(cards.filter(has_text="已完成")).to_have_count(3)
    assert re.search("甲.*乙.*丙", chat.answers.last.inner_text(), re.S)
    (run,) = lab.runs(chat.thread)
    assert run["status"] == "succeeded"
    subs = children(lab, run["uuid"])
    assert [s["status"] for s in subs] == ["succeeded"] * 3
    assert {str(s["parent_run_uuid"]) for s in subs} == {run["uuid"]}
    done = lab.events(run["uuid"], "subagent.finished")
    assert len(done) == 3


@pytest.mark.case("SUB-P03")
def test_sub_p03(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    chief = team(lab, WORKER, ["filesystem"], mode="manual")
    chat = new_chat(lab, ui, MEMBER, chief)
    page, name = chat.page, f"{lab.mark}.txt"
    watch(page)
    chat.send(
        f"派一个任务给协作智能体：「写一个文件 {name}，内容是「一」，然后只回复「写好了」」。"
        "它做完以后你只回复「完成」"
    )
    waiting = chat.approvals.filter(has_text="等待你确认")
    expect(waiting.first).to_be_visible(timeout=300_000)
    expect(waiting.first).to_contain_text("委派任务给子智能体需要确认")
    expect(page.locator("details[class*='subagent']").first).to_contain_text("未开始")
    screens.take(page, "子智能体要批准")
    agree(lab, chat)
    (run,) = lab.runs(chat.thread)
    subs = children(lab, run["uuid"])
    assert run["status"] == "succeeded"
    expect(chat.answers.last).to_contain_text("完成")
    assert [s["status"] for s in subs] == ["succeeded"]
    kept = lab.approvals(subs[0]["uuid"])
    assert {(a["status"], str(a["decided_by_uuid"])) for a in kept} == {
        ("approved", lab[MEMBER].id)
    }
    assert name in lab.files(MEMBER, chat.thread)


@pytest.mark.case("SUB-P04")
def test_sub_p04(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    chief = team(lab, "你是测试助手。", [])
    chat = new_chat(lab, ui, MEMBER, chief)
    page = chat.page
    watch(page)
    chat.send(
        "在同一次回复里同时派两个一样的任务给协作智能体：「从一数到五百，每个数占一行，不要省略」"
    )
    cards = page.locator("details[class*='subagent']")
    expect(cards.filter(has_text="执行中")).to_have_count(2, timeout=180_000)
    page.wait_for_timeout(8000)
    chat.stop_button.click()
    expect(chat.send_button).to_be_visible(timeout=10_000)
    screens.take(page, "一起停止")
    expect(cards.filter(has_text="执行中")).to_have_count(0)
    before = cards.all_inner_texts()
    page.wait_for_timeout(10_000)
    strip = re.compile(r"刚刚|\d+ (秒|分钟)前")
    assert [strip.sub("", t) for t in cards.all_inner_texts()] == [strip.sub("", t) for t in before]
    (run,) = lab.runs(chat.thread)
    subs = children(lab, run["uuid"])
    assert [r["status"] for r in (run, *subs)] == ["cancelled"] * 3
