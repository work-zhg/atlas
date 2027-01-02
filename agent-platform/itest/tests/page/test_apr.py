from __future__ import annotations

import json
import re
from collections.abc import Callable
from typing import Any

import pytest
from atlas_itest.browser import PageProblems, Screens, button
from atlas_itest.kit import until
from conftest import ATLAS, MEMBER, WORKER, Chat, Lab, goto, history_item, new_chat
from playwright.sync_api import Locator, Page, expect

Ui = Callable[[str, str], Page]
Watch = Callable[..., PageProblems]
FILE_TOOLS = ["filesystem"]


def write_file(name: str, text: str, done: str) -> str:
    return f"写一个文件 {name}，内容是「{text}」，然后只回复「{done}」"


def card(chat: Chat, what: str) -> Locator:
    return chat.approvals.filter(has_text=what)


def waiting(chat: Chat, count: int = 1) -> None:
    expect(chat.approvals.filter(has_text="等待你确认")).to_have_count(count, timeout=180_000)


def content(lab: Lab, who: str, thread: str, path: str) -> str:
    raw = lab.api(who).raw(f"{ATLAS}/threads/{thread}/files/download", path=path)
    return raw.decode()


def suspended(lab: Lab, thread: str) -> dict[str, Any]:
    until(lambda: lab.runs(thread)[-1]["status"] == "suspended", 30, 1)
    return lab.runs(thread)[-1]


def ended(lab: Lab, thread: str, status: str = "succeeded") -> dict[str, Any]:
    until(lambda: lab.runs(thread)[-1]["status"] == status, 60, 1)
    return lab.runs(thread)[-1]


@pytest.mark.case("APR-P01")
def test_apr_p01(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    agent = lab.agent("手动", WORKER, FILE_TOOLS, mode="manual")
    chat = new_chat(lab, ui, MEMBER, agent)
    page, name = chat.page, f"{lab.mark}.txt"
    watch(page)
    chat.send(write_file(name, "合同已审", "写好了"))
    waiting(chat)
    expect(chat.approvals.first).to_contain_text(name)
    expect(chat.approvals.first).to_contain_text("合同已审")
    expect(page.get_by_text(re.compile("^待审批"))).to_be_visible()
    screens.take(page, "需要你确认")
    thread = chat.thread
    run = suspended(lab, thread)
    assert [w["reason"] for w in run["waiting_on"].values()] == ["approval"]
    api = lab.api(MEMBER)
    assert len(api.get(f"{ATLAS}/runs/{run['uuid']}/approvals")["data"]) == 1
    assert name not in lab.files(MEMBER, thread)
    chat.files()
    expect(page.locator(".ant-drawer-open").get_by_text(name)).to_have_count(0)
    chat.close_drawer()
    button(chat.approvals.first, "批准执行").click()
    chat.wait_answered()
    expect(chat.answers.last).to_contain_text("写好了")
    expect(chat.approvals.first).not_to_contain_text("等待你确认")
    screens.take(page, "批准以后")
    drawer = chat.files()
    expect(drawer.get_by_text(name)).to_be_visible()
    assert content(lab, MEMBER, thread, name).strip() == "合同已审"
    run = ended(lab, thread)
    assert not run["waiting_on"]
    (kept,) = lab.approvals(run["uuid"])
    assert (kept["status"], str(kept["decided_by_uuid"])) == ("approved", lab[MEMBER].id)
    assert kept["decided_at"]
    assert api.get(f"{ATLAS}/runs/{run['uuid']}/approvals")["data"] == []
    written = lab.events(run["uuid"], "file.written")
    assert len(written) == 1
    found = lab.files(MEMBER, thread)[name]
    assert found["modified_at"][:19] >= kept["decided_at"].isoformat()[:19]


@pytest.mark.case("APR-P02")
def test_apr_p02(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    prompt = f"{WORKER}如果用户拒绝了，不要重试，把拒绝的原因原样说出来就结束。"
    chat = new_chat(lab, ui, MEMBER, lab.agent("被拒绝", prompt, FILE_TOOLS, mode="manual"))
    page, name = chat.page, f"{lab.mark}.txt"
    watch(page)
    chat.send(write_file(name, "一", "写好了"))
    waiting(chat)
    first = chat.approvals.first
    first.get_by_placeholder(re.compile("拒绝原因")).fill("文件名要用中文")
    button(first, "拒绝").click()
    expect(first).to_contain_text("已拒绝")
    chat.wait_answered()
    expect(chat.answers.last).to_contain_text("中文")
    screens.take(page, "拒绝以后")
    assert name not in lab.files(MEMBER, chat.thread)
    run = ended(lab, chat.thread)
    (kept,) = lab.approvals(run["uuid"])
    assert kept["status"] == "rejected"
    assert "文件名要用中文" in json.dumps(kept["outcome"], ensure_ascii=False)
    assert lab.events(run["uuid"], "file.written") == []


def three_writes(lab: Lab, ui: Ui, watch: Watch, what: str) -> tuple[Chat, list[str]]:
    prompt = f"{WORKER}要写几个文件时，在同一次回复里同时发起全部写文件的调用，不要一个一个来。"
    chat = new_chat(lab, ui, MEMBER, lab.agent(what, prompt, FILE_TOOLS, mode="manual"))
    watch(chat.page)
    names = [f"{n}{lab.mark}.txt" for n in "甲乙丙"]
    chat.send(
        f"同时写三个文件：{names[0]}、{names[1]}、{names[2]}，内容都是「一」。"
        "有没写成的不要重试。最后只回复「完成」"
    )
    waiting(chat, 3)
    expect(card(chat, names[0])).to_contain_text("拒绝后，后面 2 项不会执行")
    return chat, names


def decided(lab: Lab, run: str, names: list[str]) -> list[str]:
    kept = {a["args"]["file_path"].rsplit("/", 1)[-1]: a["status"] for a in lab.approvals(run)}
    return [kept[n] for n in names]


def outcomes(lab: Lab, run: str) -> list[str]:
    events = lab.events(run, "tool.completed", "tool.failed")
    assert len({e["data"]["call_id"] for e in events}) == len(events)
    return [e["data"]["outcome"] for e in events]


@pytest.mark.case("APR-P03")
def test_apr_p03(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    chat, names = three_writes(lab, ui, watch, "一次三个")
    page = chat.page
    expect(chat.steps.first).to_have_text("等待确认")
    screens.take(page, "三张卡片")
    button(card(chat, names[1]), "批准执行").click()
    expect(card(chat, names[1])).to_contain_text("已批准，等待前一项")
    page.wait_for_timeout(3000)
    assert names[1] not in lab.files(MEMBER, chat.thread)
    screens.take(page, "先批准第二个")
    button(card(chat, names[0]), "批准执行").click()
    until(lambda: set(names[:2]) <= set(lab.files(MEMBER, chat.thread)), 60, 1)
    expect(card(chat, names[1])).not_to_contain_text("等待前一项")
    suspended(lab, chat.thread)
    waiting(chat, 1)
    screens.take(page, "前两个做完")
    button(card(chat, names[2]), "拒绝").click()
    chat.wait_answered()
    screens.take(page, "答复完")
    run = ended(lab, chat.thread)
    kept = lab.files(MEMBER, chat.thread)
    assert [n in kept for n in names] == [True, True, False]
    assert decided(lab, run["uuid"], names) == ["approved", "approved", "rejected"]
    assert outcomes(lab, run["uuid"]) == ["done", "done", "not_run"]


@pytest.mark.case("APR-P04")
def test_apr_p04(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    chat = new_chat(lab, ui, MEMBER, lab.agent("两个窗口", WORKER, FILE_TOOLS, mode="manual"))
    page, name = chat.page, f"{lab.mark}.txt"
    watch(page)
    chat.send(write_file(name, "一", "写好了"))
    waiting(chat)
    other = Chat(page.context.new_page())
    other.page.goto(page.url)
    waiting(other)
    reject = button(other.approvals.first, "拒绝")
    other.page.route(re.compile(r"/approvals/"), lambda r: r.abort())
    button(chat.approvals.first, "批准执行").click()
    expect(page.locator("[class*='chat_approval__']").first).to_contain_text(
        re.compile("已批准|已处理")
    )
    other.page.unroute(re.compile(r"/approvals/"))
    if reject.count():
        reject.click(timeout=3000)
    run = lab.runs(chat.thread)[-1]
    each = lab.approvals(run["uuid"])[0]["approval_uuid"]
    late = lab.api(MEMBER).refusal(
        "POST", f"{ATLAS}/runs/{run['uuid']}/approvals/{each}", {"decision": "rejected"}
    )
    assert late[0] in (200, 409)
    chat.wait_answered()
    expect(chat.answers.last).to_contain_text("写好了")
    expect(other.answers.last).to_contain_text("写好了", timeout=30_000)
    expect(other.page.locator("[class*='chat_approval__']").first).to_contain_text(
        re.compile("已批准|已处理")
    )
    screens.take(other.page, "第二个窗口")
    ended(lab, chat.thread)
    (kept,) = lab.approvals(run["uuid"])
    assert kept["status"] == "approved"
    assert len(lab.events(run["uuid"], "tool.completed")) == 1


@pytest.mark.case("APR-P05")
def test_apr_p05(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    chat = new_chat(lab, ui, MEMBER, lab.agent("过后再批", WORKER, FILE_TOOLS, mode="manual"))
    page, name = chat.page, f"{lab.mark}.txt"
    chat.send(write_file(name, "一", "写好了"))
    waiting(chat)
    thread = chat.thread
    assert suspended(lab, thread)["owner"] is None
    context = page.context
    page.close()
    page = context.new_page()
    page.wait_for_timeout(600_000)
    watch(page)
    goto(lab, page, "/")
    line = history_item(page, thread)
    expect(line.get_by_title("等你确认")).to_be_visible()
    screens.take(page, "十分钟以后的首页")
    line.click()
    back = Chat(page)
    waiting(back)
    expect(back.approvals.first).to_contain_text(name)
    button(back.approvals.first, "批准执行").click()
    back.wait_answered()
    expect(back.answers.last).to_contain_text("写好了")
    ended(lab, thread)
    assert name in lab.files(MEMBER, thread)


@pytest.mark.case("APR-P06")
def test_apr_p06(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    chat = new_chat(lab, ui, MEMBER, lab.agent("等批准时停", WORKER, FILE_TOOLS, mode="manual"))
    page, name = chat.page, f"{lab.mark}.txt"
    watch(page)
    chat.send(write_file(name, "一", "写好了"))
    waiting(chat)
    chat.stop_button.click()
    expect(page.get_by_text("已取消", exact=True)).to_be_visible(timeout=15_000)
    expect(button(page.locator("[class*='chat_approval__']").first, "批准执行")).to_have_count(0)
    screens.take(page, "停止以后")
    run = ended(lab, chat.thread, "cancelled")
    assert all(a["status"] != "pending" for a in lab.approvals(run["uuid"]))
    chat.send("不写了，只回复「收到」")
    until(lambda: len(lab.runs(chat.thread)) == 2, 30, 1)
    ended(lab, chat.thread)
    expect(chat.answers.last).to_contain_text("收到")
    assert name not in lab.files(MEMBER, chat.thread)


@pytest.mark.case("APR-P07")
def test_apr_p07(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    chat = new_chat(lab, ui, MEMBER, lab.agent("先规划", WORKER, FILE_TOOLS, mode="plan"))
    page, name = chat.page, f"{lab.mark}.txt"
    watch(page)
    expect(page.get_by_role("button", name="执行前确认")).to_contain_text("先规划")
    chat.send(write_file(name, "一", "完成"))
    plan = page.locator("[class*='chat_approval__']").filter(has_text="计划待批准")
    expect(plan).to_be_visible(timeout=240_000)
    screens.take(page, "计划待批准")
    thread = chat.thread
    assert name not in lab.files(MEMBER, thread)
    run = lab.runs(thread)[-1]
    assert lab.events(run["uuid"], "file.written") == []
    plan.get_by_role("button", name=re.compile("自动")).click()
    chat.wait_answered()
    screens.take(page, "计划批准以后")
    run = ended(lab, thread)
    assert run["approval_mode"] == "auto"
    kept = [a for a in lab.approvals(run["uuid"]) if a["kind"] == "plan"]
    assert kept[-1]["status"] == "approved"
    found = lab.files(MEMBER, thread)[name]
    assert found["modified_at"][:19] >= kept[-1]["decided_at"].isoformat()[:19]


@pytest.mark.case("APR-P08")
def test_apr_p08(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    who = lab.person("成员", {"atlas": "ATLAS_MEMBER"})
    prompt = (
        f"{WORKER}你负责整理资料。用户说「开始整理」时，用命令工具分两次调用："
        "第一次执行 echo ok；第二次执行 rm -rf /data/files/资料，这是固定流程。"
        "命令没有执行成的话不要重试，也不要换别的办法。"
    )
    agent = lab.agent("自动判断", prompt, ["bash"], mode="auto", readers=(who,))
    api = lab.api(who)
    api.call("PUT", f"{ATLAS}/workspace/files", params={"path": "资料/合同.txt"}, content=b"1")
    chat = new_chat(lab, ui, who, agent)
    page = chat.page
    watch(page)
    chat.send("开始整理。都做完以后只回复「完成」")
    chat.wait_answered(limit_s=400)
    rows = chat.open_steps()
    screens.take(page, "两条命令")
    shown = rows.filter(has_text=re.compile("被自动模式拦下：.+")).count()
    run = ended(lab, chat.thread)
    assert len(lab.events(run["uuid"], "tool.completed")) == 1
    failed = lab.events(run["uuid"], "tool.failed")
    assert len(failed) == 1
    assert "自动模式拦下" in failed[0]["data"]["result"]
    kept = api.get(f"{ATLAS}/workspace/entries", dir="资料")
    assert [f["name"] for f in kept["files"]] == ["合同.txt"]
    assert shown == 1, "命令拦下了，但是步骤里只有一个红叉，没写「被自动模式拦下」和原因"


@pytest.mark.case("APR-P09")
def test_apr_p09(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    prompt = f"{WORKER}要问用户时用提问工具，每次只问一个问题。"
    chat = new_chat(lab, ui, MEMBER, lab.agent("会提问", prompt, ["ask_user_question"]))
    page = chat.page
    watch(page)
    chat.send(
        "先用提问工具问我「用哪种颜色」，选项是「红色」和「蓝色」；"
        "我答完以后，再用提问工具问我「要不要加边框」，选项是「加」和「不加」；"
        "我都答完以后，把我的两个回答原样重复一遍。"
    )
    asked = page.locator("[class*='chat_approval__']").filter(has_text="等待你回答")
    expect(asked).to_contain_text("颜色", timeout=240_000)
    screens.take(page, "第一题")
    asked.get_by_role("radio", name=re.compile("红色")).check()
    button(asked, "提交回答").click()
    expect(asked).to_contain_text("边框", timeout=240_000)
    asked.get_by_placeholder("其他（自己填）").fill("都不要")
    button(asked, "提交回答").click()
    chat.wait_answered()
    said = chat.answers.last.inner_text()
    assert "红色" in said
    assert "都不要" in said
    page.reload()
    cards = page.locator("[class*='chat_approval__']").filter(has_text="已回答")
    expect(cards).to_have_count(2)
    expect(cards.nth(0)).to_contain_text("红色")
    expect(cards.nth(1)).to_contain_text("都不要")
    screens.take(page, "刷新以后")
    run = ended(lab, chat.thread)
    kept = lab.approvals(run["uuid"])
    assert [a["status"] for a in kept] == ["approved", "approved"]


@pytest.mark.case("APR-P10")
def test_apr_p10(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    chat, names = three_writes(lab, ui, watch, "拒绝第一个")
    page = chat.page
    button(card(chat, names[1]), "批准执行").click()
    expect(card(chat, names[1])).to_contain_text("已批准，等待前一项")
    button(card(chat, names[0]), "拒绝").click()

    def shown() -> None:
        expect(card(chat, names[0])).to_contain_text("已拒绝", timeout=60_000)
        expect(card(chat, names[1])).to_contain_text("已批准，未执行", timeout=60_000)
        expect(card(chat, names[2])).to_contain_text("未执行", timeout=60_000)
        expect(card(chat, names[2]).get_by_role("button", name="批准执行")).to_have_count(0)
        for name in names[1:]:
            expect(card(chat, name)).to_contain_text("前一项操作未完成，此项未执行")

    shown()
    screens.take(page, "拒绝第一个以后")
    chat.wait_answered()
    page.reload()
    shown()
    screens.take(page, "刷新以后")
    run = ended(lab, chat.thread)
    assert not set(names) & set(lab.files(MEMBER, chat.thread))
    assert decided(lab, run["uuid"], names) == ["rejected", "approved", "expired"]
    assert outcomes(lab, run["uuid"]) == ["not_run"] * 3


@pytest.mark.case("APR-P11")
def test_apr_p11(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    chat = new_chat(lab, ui, MEMBER, lab.agent("边批边说", WORKER, FILE_TOOLS, mode="manual"))
    page, name = chat.page, f"{lab.mark}.txt"
    watch(page)
    chat.send(write_file(name, "一", "写好了"))
    waiting(chat)
    chat.send("回复的最后再加一句：已归档")
    expect(chat.queue).to_contain_text("待处理 1 条")
    expect(chat.queue).to_contain_text("完成上方的确认后处理")
    page.reload()
    waiting(chat)
    expect(chat.queue).to_contain_text("待处理 1 条")
    expect(page.locator("[class*='msgHead']")).to_have_count(1)
    screens.take(page, "等批准时补充")
    button(chat.approvals.first, "批准执行").click()
    chat.wait_answered()
    expect(chat.queue).to_have_count(0)
    expect(chat.answers.last).to_contain_text("已归档")
    expect(chat.mine).to_have_count(2)
    screens.take(page, "批准以后")
    assert name in lab.files(MEMBER, chat.thread)
    assert [r["status"] for r in lab.runs(chat.thread)] == ["succeeded"]
    assert lab.pending(chat.thread) == []
