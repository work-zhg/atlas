from __future__ import annotations

import os
import re
import time
from collections.abc import Callable

import pytest
from atlas_itest.browser import PageProblems, Screens, button
from atlas_itest.kit import until
from conftest import MEMBER, PLAIN, WORKER, Agent, Chat, Lab, new_chat
from playwright.sync_api import Page, expect

Ui = Callable[[str, str], Page]
Watch = Callable[..., PageProblems]
START_LIMIT_S = 480
IMAGE = os.environ.get("ITEST_CLI_IMAGE", "atlas-cli-bridge:0.4.0")


CLAUDE = {"cli_type": "claude-code", "image": IMAGE}


def coder(lab: Lab, prompt: str = PLAIN, mode: str = "auto") -> Agent:
    return lab.agent("编程助手", prompt, kind="cli", cli={**CLAUDE, "permission_mode": mode})


def spoken(chat: Chat, text: str, count: int = 1) -> list[str]:
    seen: list[str] = []
    chat.send(text)
    deadline = time.monotonic() + START_LIMIT_S
    while time.monotonic() < deadline:
        now = chat.page.locator("main, body").last.inner_text()
        for line in (x.strip() for x in now.splitlines()):
            if re.search("环境|准备|启动|就绪|连接", line) and line not in seen:
                seen.append(line)
        if chat.answers.count() >= count and not chat.stop_button.count():
            break
        assert "这一轮没有完成" not in now, now[-300:]
        chat.page.wait_for_timeout(400)
    chat.wait_answered(count)
    return seen


def pods(lab: Lab, who: str) -> list[dict[str, object]]:
    return lab.rows(
        "SELECT u.* FROM user_sandbox u WHERE u.user_uuid = %(u)s ORDER BY u.id", u=lab[who].id
    )


@pytest.mark.case("CLI-P01", "CLI-P04")
def test_cli_p01_p04(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    chat = new_chat(lab, ui, MEMBER, coder(lab))
    page = chat.page
    watch(page)
    began = time.monotonic()
    seen = spoken(chat, f"我的代号是「{lab.mark}」。只回复「你好，我在 Pod 里」")
    first_s = time.monotonic() - began
    print(f"第一轮 {first_s:.0f} 秒，等待时显示过：{seen}")
    expect(chat.answers.last).to_contain_text("我在 Pod 里")
    screens.take(page, "第一轮")
    page.reload()
    expect(chat.answers).to_have_count(1)
    expect(chat.mine).to_have_count(1)
    (run,) = lab.runs(chat.thread)
    assert run["status"] == "succeeded"
    assert run["output_tokens"] > 0
    assert [m["role"] for m in lab.messages(chat.thread)] == ["user", "assistant"]
    session = lab.rows("SELECT * FROM cli_session WHERE thread_uuid = %(t)s", t=chat.thread)
    assert len(session) == 1
    assert session[0]["agent_session_id"]

    began = time.monotonic()
    chat.ask("我的代号是什么？只回复代号", 2, START_LIMIT_S)
    second_s = time.monotonic() - began
    print(f"第二轮 {second_s:.0f} 秒")
    expect(chat.answers.last).to_contain_text(lab.mark)
    screens.take(page, "第二轮")
    assert [r["status"] for r in lab.runs(chat.thread)] == ["succeeded", "succeeded"]
    after = lab.rows("SELECT * FROM cli_session WHERE thread_uuid = %(t)s", t=chat.thread)
    assert [s["agent_session_id"] for s in after] == [session[0]["agent_session_id"]]
    assert second_s < first_s
    assert seen, "等的时候没有说正在准备环境"


@pytest.mark.case("CLI-P02")
def test_cli_p02(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    chat = new_chat(lab, ui, MEMBER, coder(lab, WORKER, "manual"))
    page, name = chat.page, f"{lab.mark}.txt"
    watch(page)
    chat.send(f"执行命令 echo 一 > {name} ，做完只回复「写好了」")
    expect(chat.approvals.filter(has_text="等待你确认")).to_have_count(1, timeout=480_000)
    expect(chat.approvals.last).to_contain_text(name)
    expect(chat.approvals.last).to_contain_text("echo")
    screens.take(page, "执行前确认")
    assert not [f for f in lab.files(MEMBER, chat.thread) if name in f]
    button(chat.approvals.last, "批准执行").click()
    chat.wait_answered(limit_s=START_LIMIT_S)
    expect(chat.answers.last).to_contain_text("写好了")
    expect(chat.files().get_by_text(name).first).to_be_visible()
    screens.take(page, "文件里有了")
    (run,) = lab.runs(chat.thread)
    assert run["status"] == "succeeded"
    assert {a["status"] for a in lab.approvals(run["uuid"])} == {"approved"}


@pytest.mark.case("CLI-P03")
def test_cli_p03(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    prompt = f"{WORKER}命令被拒绝以后不要重试，也不要换别的办法，只回复「好的，不写了」。"
    chat = new_chat(lab, ui, MEMBER, coder(lab, prompt, "manual"))
    page, name = chat.page, f"{lab.mark}.txt"
    watch(page)
    chat.send(f"执行命令 echo 一 > {name}")
    expect(chat.approvals.filter(has_text="等待你确认")).to_have_count(1, timeout=480_000)
    screens.take(page, "确认卡片")
    why = chat.approvals.last.get_by_placeholder(re.compile("拒绝原因"))
    can_say_why = bool(why.count())
    if can_say_why:
        why.fill("先不要动")
    waiting = chat.approvals.filter(has_text="等待你确认")
    refused = 0

    def over() -> bool:
        nonlocal refused
        if waiting.count():
            button(waiting.last, "拒绝").click()
            refused += 1
            expect(waiting).to_have_count(0)
        return lab.runs(chat.thread)[-1]["status"] not in ("running", "suspended", "queued")

    until(over, START_LIMIT_S, 2)
    print(f"拒绝了 {refused} 次")
    chat.open_steps()
    screens.take(page, "拒绝以后")
    (run,) = lab.runs(chat.thread)
    kept = lab.approvals(run["uuid"])
    assert {a["status"] for a in kept} == {"rejected"}
    failed = lab.events(run["uuid"], "tool.failed")
    assert len(failed) == len(kept) == refused, failed
    assert not [f for f in lab.files(MEMBER, chat.thread) if name in f]
    expect(chat.answers.last).to_be_visible()
    assert can_say_why, "确认卡片上没有填拒绝原因的地方"
    assert "先不要动" in str(failed[0]["data"]), failed[0]["data"]


@pytest.mark.case("CLI-P05")
def test_cli_p05(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    chat = new_chat(lab, ui, MEMBER, coder(lab, WORKER))
    page = chat.page
    watch(page)
    chat.send("执行命令 sleep 300 ，执行完只回复「睡醒了」")
    expect(page.get_by_text(re.compile("command=sleep 300")).first).to_be_visible(timeout=480_000)
    page.wait_for_timeout(3000)
    screens.take(page, "命令在跑")
    chat.stop_button.click()
    until(lambda: lab.runs(chat.thread)[-1]["status"] == "cancelled", 15, 0.5)
    expect(chat.stop_button).to_have_count(0)
    screens.take(page, "停止以后")
    before = chat.answers.count()
    chat.ask("不用执行命令了，只回复「收到」", before + 1, START_LIMIT_S)
    expect(chat.answers.last).to_contain_text("收到")
    assert [r["status"] for r in lab.runs(chat.thread)] == ["cancelled", "succeeded"]
