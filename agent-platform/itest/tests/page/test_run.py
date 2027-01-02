from __future__ import annotations

import hashlib
import re
from collections.abc import Callable
from typing import Any

import pytest
from atlas_itest.browser import PageProblems, Screens, dialog
from atlas_itest.kit import until
from conftest import (
    ATLAS,
    MEMBER,
    WORKER,
    Chat,
    Gateway,
    Lab,
    body_text,
    confirm,
    goto,
    history_item,
    new_chat,
)
from playwright.sync_api import BrowserContext, Page, Route, expect

Ui = Callable[[str, str], Page]
Watch = Callable[..., PageProblems]


TITLED = "thread.title_generated"


def in_order(events: list[dict[str, Any]], last_seq: int) -> None:
    seqs = [e["seq"] for e in events]
    assert seqs == sorted(set(seqs))
    assert seqs[0] == 1
    assert seqs[-1] == last_seq


def calls(lab: Lab, thread: str) -> list[dict[str, Any]]:
    return lab.rows(
        "SELECT status, error_category, input_tokens, cache_hit_tokens, cache_write_tokens,"
        " output_tokens FROM gw_model_call WHERE session_key = %(t)s ORDER BY id",
        "atlas_modelgateway",
        t=thread,
    )


@pytest.mark.case("RUN-P01")
def test_run_p01(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    who = lab.person("成员", {"atlas": "ATLAS_MEMBER"})
    agent = lab.agent("一问一答", "你是测试助手。", readers=(who,))
    page = ui(who, "/")
    watch(page)
    chat = Chat(page)
    chat.pick("选择智能体", agent.name)
    expect(page.get_by_role("button", name="选择智能体")).to_contain_text(agent.name)
    question = "用二十句话介绍北京"
    chat.send(question)
    expect(chat.mine).to_contain_text(question)
    expect(chat.stop_button).to_be_visible()
    lengths: list[int] = []
    until(lambda: chat.answers.count() > 0, 120, 0.2)
    while chat.stop_button.count():
        lengths.append(len(chat.answers.last.inner_text()) if chat.answers.count() else 0)
        page.wait_for_timeout(250)
    assert len(set(lengths)) >= 3, f"没有一段一段出现：{lengths}"
    chat.wait_answered()
    expect(history_item(page, chat.thread)).to_be_visible()
    screens.take(page, "回答写完")
    (ended,) = lab.runs(chat.thread)
    until(lambda: lab.events(ended["uuid"], TITLED), 60)
    (titled,) = lab.events(ended["uuid"], TITLED)
    expect(history_item(page, chat.thread)).to_contain_text(titled["data"]["title"])
    answer = chat.answers.last.inner_text().strip()
    page.reload()
    expect(chat.answers).to_have_count(1)
    expect(chat.mine).to_have_count(1)
    assert chat.answers.last.inner_text().strip() == answer

    thread = chat.thread
    shown = lab.api(who).get(f"{ATLAS}/threads/{thread}/messages")["data"]
    assert [m["role"] for m in reversed(shown)] == ["user", "assistant"]
    assert body_text(shown[1]) == question
    row = lab.rows("SELECT * FROM thread WHERE thread_uuid = %(t)s", t=thread)
    assert len(row) == 1
    assert (row[0]["status"], row[0]["message_count"]) == ("active", 2)
    assert str(row[0]["created_by_uuid"]) == lab[who].id
    assert [m["role"] for m in lab.messages(thread)] == ["user", "assistant"]
    (run,) = lab.runs(thread)
    assert (run["status"], run["step_count"]) == ("succeeded", 1)
    assert run["finished_at"]
    events = lab.events(run["uuid"])
    in_order(events, run["last_seq"])
    assert [events[0]["type"], *(e["type"] for e in events[-2:])] == [
        "run.started",
        "run.finished",
        TITLED,
    ]
    (call,) = calls(lab, thread)
    assert call["status"] == "ok"
    billed = call["input_tokens"] + call["cache_hit_tokens"] + call["cache_write_tokens"]
    assert run["cache_read_tokens"] <= run["input_tokens"]
    assert (run["input_tokens"], run["output_tokens"]) == (billed, call["output_tokens"])


@pytest.mark.case("RUN-P02")
def test_run_p02(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    prompt = "你是记数助手。用户发来的每一句，你只回复他到现在为止发过的全部句子，用顿号隔开。"
    chat = new_chat(lab, ui, MEMBER, lab.agent("记数", prompt))
    watch(chat.page)
    chat.ask("苹果", 1)
    chat.ask("香蕉", 2)
    last = chat.ask("橘子", 3)
    assert re.search("苹果.*香蕉.*橘子", last, re.S), last
    screens.take(chat.page, "三问三答")
    assert [t.strip() for t in chat.mine.all_inner_texts()] == ["苹果", "香蕉", "橘子"]
    kept = lab.messages(chat.thread)
    assert [m["role"] for m in kept] == ["user", "assistant"] * 3
    assert [body_text(m) for m in kept[::2]] == ["苹果", "香蕉", "橘子"]
    assert [r["status"] for r in lab.runs(chat.thread)] == ["succeeded"] * 3
    row = lab.rows("SELECT message_count FROM thread WHERE thread_uuid = %(t)s", t=chat.thread)
    assert row == [{"message_count": 6}]


@pytest.mark.case("RUN-P03")
def test_run_p03(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    agent = lab.agent("复读")
    thread = lab.chatted(MEMBER, agent, "回复「一」")
    page = ui(MEMBER, f"/chat/{thread}")
    watch(page)
    chat = Chat(page)
    expect(chat.answers).to_have_count(1)

    def slow(route: Route) -> None:
        page.wait_for_timeout(2000)
        route.continue_()

    page.route(re.compile(rf"/threads/{thread}/runs$"), slow)
    chat.box.fill("回复「收到」")
    chat.send_button.dblclick(force=True)
    chat.wait_answered(2)
    screens.take(page, "连点两次以后")
    expect(chat.mine).to_have_count(2)
    said = [m for m in lab.messages(thread) if m["role"] == "user"]
    assert [body_text(m) for m in said] == ["回复「一」", "回复「收到」"]
    assert [r["status"] for r in lab.runs(thread)] == ["succeeded", "succeeded"]


@pytest.mark.case("RUN-P04")
def test_run_p04(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    chat = new_chat(lab, ui, MEMBER, lab.agent("长回答", "你是测试助手。"))
    page = chat.page
    watch(page)
    chat.send("从一数到三百，每个数占一行，用汉字写，不要省略")
    until(lambda: chat.answers.count() > 0 and len(chat.answers.last.inner_text()) > 15, 240, 0.3)
    chat.stop_button.click()
    expect(chat.send_button).to_be_visible(timeout=5_000)
    expect(page.get_by_text("已取消", exact=True)).to_be_visible()
    kept = chat.answers.last.inner_text().strip()
    screens.take(page, "停止以后")
    assert "三百" not in kept
    page.reload()
    expect(chat.answers.first).to_contain_text(kept[:10])
    expect(page.get_by_text("已取消", exact=True)).to_be_visible()
    screens.take(page, "刷新以后")
    first = lab.runs(chat.thread)[0]
    assert (first["status"], bool(first["finished_at"])) == ("cancelled", True)
    assert lab.events(first["uuid"])[-1]["type"] == "run.cancelled"
    chat.send("不用数了，只回复「继续」")
    until(lambda: len(lab.runs(chat.thread)) == 2, 30, 1)
    lab.finished(MEMBER, lab.runs(chat.thread)[1]["uuid"])
    expect(chat.answers.last).to_contain_text("继续")
    assert [r["status"] for r in lab.runs(chat.thread)] == ["cancelled", "succeeded"]


@pytest.mark.case("RUN-P07")
def test_run_p07(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    agent = lab.agent("起标题", "你是测试助手，回答不超过二十个字。")
    chat = new_chat(lab, ui, MEMBER, agent)
    page = chat.page
    watch(page)
    chat.ask("北京周末去哪里爬山比较好")
    first = chat.thread

    def title(thread: str) -> dict[str, Any]:
        found = lab.rows("SELECT title, title_source FROM thread WHERE thread_uuid=%(t)s", t=thread)
        return found[0]

    until(lambda: title(first)["title_source"] == "generated", 90, 2)
    named = title(first)["title"]
    assert named
    expect(history_item(page, first)).to_contain_text(named, timeout=30_000)
    screens.take(page, "自动起的标题")

    second = lab.thread(MEMBER, agent)
    goto(lab, page, f"/chat/{second}")
    page.locator("header").get_by_role("button", name="更多").last.click()
    page.get_by_role("menuitem", name="重命名").click()
    box = dialog(page, "重命名对话")
    mine = lab.named("我的名字")
    box.locator("input").fill(mine)
    box.get_by_role("button", name=re.compile(r"保\s*存")).click()
    expect(box).to_be_hidden()
    chat.ask("北京冬天冷不冷")
    page.wait_for_timeout(15_000)
    assert title(second) == {"title": mine, "title_source": "manual"}
    page.reload()
    expect(history_item(page, second)).to_contain_text(mine)


@pytest.mark.case("RUN-P08")
def test_run_p08(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    chat = new_chat(lab, ui, MEMBER, lab.agent("收到", "无论用户说什么，只回复「收到」。"))
    page = chat.page
    watch(page)
    long = "".join(f"第{n}条合同约定甲方按期付款。" for n in range(1, 1400))[:20_000]
    texts = [
        long,
        "表情 👩🏽‍💻🇨🇳 少见字 𠮷龘㐂 组合 é",
        "```python\ndef f(a: int) -> int:\n    return a * 2\n```",
        '<b onclick="alert(1)">粗</b><img src=x onerror="document.title=\'坏了\'">'
        "<script>1</script>",
    ]
    for n, text in enumerate(texts, 1):
        chat.ask(text, n)
        shown = chat.mine.nth(n - 1)
        expect(shown).to_contain_text(re.sub(r"\s+", " ", text)[:60].strip("`"))
    assert page.title() != "坏了"
    assert page.locator("[class*='userMsg'] img, [class*='userMsg'] script").count() == 0
    wide = page.evaluate(
        "document.documentElement.scrollWidth - document.documentElement.clientWidth"
    )
    assert wide <= 0
    screens.take(page, "四条特殊文字")
    kept = [body_text(m) for m in lab.messages(chat.thread) if m["role"] == "user"]
    assert kept == texts


@pytest.mark.case("RUN-P09")
def test_run_p09(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    agent = lab.agent("待删除")
    first = lab.chatted(MEMBER, agent, f"回复「{lab.mark}甲」")
    second = lab.chatted(MEMBER, agent, f"回复「{lab.mark}乙」")
    before = len(lab.messages(second))
    page = ui(MEMBER, f"/chat/{first}")
    problems = watch(page, r"返回 404")
    line = history_item(page, first)
    line.hover()
    line.get_by_role("button", name="更多").click()
    page.get_by_role("menuitem", name="删除").click()
    confirm(page, "删除")
    expect(history_item(page, first)).to_have_count(0)
    page.wait_for_url(re.compile(r"/atlas-ui/?$"))
    early = [p for p in problems.take() if "404" in p]
    page.reload()
    expect(history_item(page, second)).to_be_visible()
    page.get_by_role("button", name="搜索对话").click()
    page.get_by_placeholder(re.compile("搜标题")).fill(f"{lab.mark}甲")
    expect(page.get_by_text("没有找到", exact=True)).to_be_visible()
    goto(lab, page, f"/chat/{first}")
    expect(page.get_by_text(re.compile("不存在|找不到"))).to_be_visible()
    screens.take(page, "打开删掉的会话")
    assert lab.api(MEMBER).status("GET", f"{ATLAS}/threads/{first}") == 404
    for table in ("thread", "message", "run"):
        left = lab.rows(f"SELECT 1 FROM {table} WHERE thread_uuid = %(t)s", t=first)
        assert left == [], table
    assert len(lab.messages(second)) == before
    assert early == [], "删除以后页面还去请求已经删掉的会话"


@pytest.mark.case("RUN-P10")
def test_run_p10(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    chat = new_chat(lab, ui, MEMBER, lab.agent("想一想", "你是测试助手，先仔细想再回答。"))
    page = chat.page
    watch(page)
    chat.ask("鸡兔同笼，头 35 个，脚 94 只，各有几只？只回答数字")
    block = page.locator("[class*='thinkingHead']").first
    expect(block).to_contain_text(re.compile(r"已思考 .*秒"))
    lasted = block.inner_text().strip()
    if block.get_attribute("aria-expanded") == "false":
        block.click()
    thought = page.locator("[class*='thinkingBody']").first.inner_text().strip()
    assert thought
    screens.take(page, "思考内容")
    assert thought not in chat.answers.last.inner_text()
    block.click()
    expect(page.locator("[class*='thinkingBody']")).to_have_count(0)
    page.reload()
    expect(page.locator("[class*='thinkingHead']").first).to_have_text(lasted)
    (run,) = lab.runs(chat.thread)
    assert run["status"] == "succeeded"
    answer = lab.messages(chat.thread)[-1]
    assert thought not in body_text(answer)


@pytest.mark.case("RUN-P12")
def test_run_p12(lab: Lab, ui: Ui, watch: Watch, screens: Screens, gateway: Gateway) -> None:
    small = gateway.model("小窗口", gateway.key)
    model = {"model": small, "max_output_tokens": 4096}
    agent = lab.agent("压缩", "你是测试助手，回答不超过三十个字。", model=model)
    gateway.allow(agent, [small])
    terms = " ".join(hashlib.md5(f"{n}".encode()).hexdigest() for n in range(800))
    asked = [
        f"我在审一份合同，编号是 {lab.mark}，下面是每一条的流水号，只回复「收到」：{terms}",
        "合同里付款期限一般写多久",
        "违约金一般怎么约定",
        "合同盖什么章",
    ]
    thread = lab.chatted(MEMBER, agent, *asked)
    page = ui(MEMBER, f"/chat/{thread}")
    watch(page)
    chat = Chat(page)
    expect(chat.answers).to_have_count(4, timeout=60_000)
    screens.take(page, "压缩以前")
    meter = page.locator("header button").filter(has=page.locator(".ant-progress"))
    expect(meter).to_be_visible()
    meter.click()
    box = dialog(page, "上下文")
    box.get_by_role("button", name="立即压缩").click()
    expect(
        page.locator(".ant-message-notice").filter(has_text=re.compile(r"已压缩 \d+ 条"))
    ).to_be_visible(timeout=120_000)
    last = chat.ask("我那份合同的编号是什么？只回复编号", 5)
    assert lab.mark in last
    screens.take(page, "压缩以后")
    for text in asked:
        expect(chat.mine.filter(has_text=text[:30])).to_have_count(1)
    (kept,) = lab.rows("SELECT * FROM thread_context WHERE thread_uuid = %(t)s", t=thread)
    assert kept["compact_count"] == 1
    assert lab.rows(
        "SELECT 1 FROM message WHERE thread_uuid = %(t)s AND kind = 'rewrite'", t=thread
    )
    assert len(lab.messages(thread)) == 10


@pytest.mark.case("RUN-P13")
def test_run_p13(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    model = {"model": lab.config.chat_model, "max_output_tokens": 16000}
    chat = new_chat(lab, ui, MEMBER, lab.agent("长文", "你是测试助手。", model=model))
    page = chat.page
    watch(page)
    chat.send("从一数到一千五百，每个数占一行，用汉字写，不要省略，不要说别的")
    until(lambda: chat.answers.count() > 0 and len(chat.answers.last.inner_text()) > 40, 240, 0.3)
    page.reload()
    expect(chat.answers).to_have_count(1)
    resumed = len(chat.answers.last.inner_text())
    assert chat.stop_button.count() == 1, "刷新以后没有接着写"
    other = Chat(page.context.new_page())
    other.page.goto(page.url)
    expect(other.answers).to_have_count(1)
    until(lambda: len(other.answers.last.inner_text()) > resumed + 10, 60, 0.3)
    screens.take(other.page, "第二个窗口也在写")
    chat.wait_answered()
    other.wait_answered()
    (run,) = lab.runs(chat.thread)
    assert run["status"] == "succeeded"
    kept = [m for m in lab.messages(chat.thread) if m["role"] == "assistant"]
    assert len(kept) == 1

    def plain(text: str) -> str:
        return re.sub(r"\s", "", text)

    full = plain(body_text(kept[0]))
    assert plain(chat.answers.last.inner_text()) == full
    assert plain(other.answers.last.inner_text()) == full
    assert "一千五百" in full
    assert len(calls(lab, chat.thread)) == 1
    streamed = "".join(e["data"]["text"] for e in lab.events(run["uuid"], "message.delta"))
    assert plain(streamed) == full


@pytest.mark.case("RUN-P14")
def test_run_p14(
    lab: Lab, ui: Ui, watch: Watch, screens: Screens, new_context: Callable[..., BrowserContext]
) -> None:
    agent = lab.agent("排版", WORKER, ["chart"])
    chat = new_chat(lab, ui, MEMBER, agent)
    page = chat.page
    watch(page)
    link = "https://example.com/" + "a" * 160
    chat.send(
        "先用图表工具画一个柱状图：一月 10、二月 20、三月 15。"
        "然后把下面的内容原样回复出来，是 Markdown，不要放进代码块里：\n\n"
        "| 名称 | 数量 | 说明 | 备注 | 负责人 |\n|---|---|---|---|---|\n"
        "| 合同 | 3 | 一段比较长的说明文字放在这里 | 无 | 甲 |\n\n"
        "```python\nprint('一')\n```\n\n```sql\nSELECT 1;\n```\n\n```json\n{\"a\": 1}\n```\n\n"
        f"$$E = mc^2$$\n\n{link}"
    )
    chat.wait_answered()
    answer = chat.answers.last
    expect(answer.locator("table td").first).to_be_visible()
    border = answer.locator("table td").first.evaluate(
        "e => ['Top', 'Bottom', 'Left', 'Right'].some("
        "s => parseFloat(getComputedStyle(e)['border' + s + 'Width']) > 0)"
    )
    assert border, "表格没有边框"
    expect(answer.locator("pre")).to_have_count(3)
    assert answer.locator(
        "pre span[class*='hljs'], pre span[class*='token'], pre span[style]"
    ).count()
    expect(answer.locator(".katex").first).to_be_visible()
    chart = page.locator("[class*='chart'] canvas, [class*='chart'] svg").first
    expect(chart).to_be_visible(timeout=20_000)
    screens.take(page, "各种内容")
    page.context.grant_permissions(["clipboard-read", "clipboard-write"])
    code = answer.locator("pre").first
    code.hover()
    answer.get_by_role("button", name="复制代码").first.click()
    assert page.evaluate("navigator.clipboard.readText()").strip() == "print('一')"
    page.set_viewport_size({"width": 390, "height": 844})
    page.wait_for_timeout(500)
    screens.take(page, "手机宽度")
    wide = page.evaluate(
        "document.documentElement.scrollWidth - document.documentElement.clientWidth"
    )
    assert wide <= 0, f"横向多出 {wide} 像素"
    assert [r["status"] for r in lab.runs(chat.thread)] == ["succeeded"]


@pytest.mark.case("RUN-P06")
def test_run_p06(lab: Lab, ui: Ui, watch: Watch, screens: Screens, gateway: Gateway) -> None:
    fake = f"demo_{lab.mark}_secret"
    broken = {
        "密钥错误": gateway.model("密钥错误", fake),
        "连不上": gateway.model("连不上", fake, f"{lab.config.base_url}:9"),
    }
    agent = lab.agent("报错", readers=(MEMBER,))
    gateway.allow(agent, [lab.config.chat_model, *broken.values()])
    wrong = []
    for what, model in broken.items():
        chat = new_chat(lab, ui, MEMBER, agent)
        page = chat.page
        watch(page)
        chat.pick("模型", model)
        chat.send("回复「收到」")
        alert = page.locator(".ant-alert").filter(has_text="这一轮没有完成")
        expect(alert).to_be_visible(timeout=120_000)
        screens.take(page, what)
        said = page.locator("main").inner_text()
        for secret in (fake, ":9/", "Unauthorized", "Traceback", "Connection"):
            assert secret not in said, f"页面上出现了 {secret}"
        (run,) = lab.runs(chat.thread)
        assert run["status"] == "failed"
        assert fake not in (run["error_message"] or "")
        if run["error_kind"] != "model_unavailable":
            wrong.append(f"{what}：{run['error_kind']}，页面上写的是「{alert.inner_text()}」")
        (call,) = [c for c in calls(lab, chat.thread) if c["status"] == "error"][-1:]
        assert call["error_category"]
        chat.pick("模型", lab.model_title())
        chat.send("回复「收到」")
        until(lambda t=chat.thread: len(lab.runs(t)) == 2, 30, 1)
        assert lab.finished(MEMBER, lab.runs(chat.thread)[1]["uuid"])["status"] == "succeeded"
        expect(chat.answers.last).to_contain_text("收到")
    assert wrong == [], "\n".join(wrong)


@pytest.mark.case("RUN-P11")
def test_run_p11(lab: Lab, ui: Ui, watch: Watch, screens: Screens, gateway: Gateway) -> None:
    second = gateway.model("二号", gateway.key)
    hidden = gateway.model("没权限", gateway.key)
    agent = lab.agent("换模型")
    gateway.allow(agent, [lab.config.chat_model, second])
    chat = new_chat(lab, ui, MEMBER, agent)
    page = chat.page
    watch(page)
    page.get_by_role("button", name="模型", exact=True).click()
    menu = page.locator(".ant-dropdown:not(.ant-dropdown-hidden)").last
    expect(menu).to_contain_text(second)
    expect(menu).not_to_contain_text(hidden)
    screens.take(page, "模型列表")
    menu.get_by_role("menuitem").filter(has_text=second).click()
    chat.ask("回复「一」")
    page.reload()
    expect(page.get_by_role("button", name="模型", exact=True)).to_contain_text(second)
    chat.ask("回复「二」", 2)
    used = lab.rows(
        "SELECT model FROM gw_model_call WHERE session_key = %(t)s ORDER BY id",
        "atlas_modelgateway",
        t=chat.thread,
    )
    assert {u["model"] for u in used} == {second}
    assert lab.rows("SELECT model FROM thread WHERE thread_uuid=%(t)s", t=chat.thread) == [
        {"model": second}
    ]
    body = {"content": [{"type": "text", "text": "回复「三」"}], "model": hidden}
    lab.api(MEMBER).post(f"{ATLAS}/threads/{chat.thread}/runs", body)
    until(lambda: lab.runs(chat.thread)[-1]["status"] == "failed", 60, 1)
    last = lab.runs(chat.thread)[-1]
    assert last["error_kind"] == "capability_unavailable"
    assert "模型管理员" in last["error_message"]


def at_work(lab: Lab, ui: Ui, watch: Watch, what: str, seconds: int) -> Chat:
    chat = new_chat(lab, ui, MEMBER, lab.agent(what, WORKER, ["bash"]))
    watch(chat.page)
    chat.send(f"用命令工具执行一次 sleep {seconds}，执行完只回复「好了」")
    running = chat.page.get_by_text(re.compile(f"正在.*sleep {seconds}"))
    expect(running.first).to_be_visible(timeout=240_000)
    return chat


def said_by_user(lab: Lab, thread: str) -> list[str]:
    return [body_text(m) for m in lab.messages(thread) if m["role"] == "user"]


@pytest.mark.case("RUN-P15")
def test_run_p15(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    chat = at_work(lab, ui, watch, "边做边说", 25)
    page, more = chat.page, "回复的最后再加一句：已核对"
    chat.send(more)
    expect(chat.queue).to_contain_text("待处理 1 条")
    expect(chat.queue).to_contain_text("当前步骤完成后处理")
    expect(chat.queued(more)).to_be_visible()
    screens.take(page, "待处理")
    expect(chat.queue).to_have_count(0, timeout=120_000)
    chat.wait_answered()
    expect(chat.answers.last).to_contain_text("已核对")
    expect(chat.mine).to_have_count(2)
    screens.take(page, "处理以后")
    answer = chat.answers.last.inner_text()
    page.reload()
    expect(chat.answers.last).to_have_text(answer)
    expect(chat.mine).to_have_count(2)
    screens.take(page, "刷新以后")
    thread = chat.thread
    (run,) = lab.runs(thread)
    assert run["status"] == "succeeded"
    assert said_by_user(lab, thread)[1] == more
    assert lab.pending(thread) == []
    (taken,) = lab.events(run["uuid"], "input.taken")
    (done,) = lab.events(run["uuid"], "tool.completed")
    assert taken["seq"] > done["seq"]


@pytest.mark.case("RUN-P16")
def test_run_p16(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    chat = at_work(lab, ui, watch, "改了再说", 25)
    page = chat.page
    chat.send("回复的最后再加一句：改之前")
    chat.send("回复的最后再加一句：要撤回的")
    expect(chat.queue).to_contain_text("待处理 2 条")
    screens.take(page, "两条")
    chat.queued("改之前").get_by_role("button", name="修改").click()
    chat.queue.get_by_role("textbox", name="修改").fill("回复的最后再加一句：改之后")
    chat.queue.get_by_role("button", name="保存").click()
    expect(chat.queued("改之后")).to_be_visible()
    chat.queued("要撤回的").get_by_role("button", name="撤回").click()
    expect(chat.queue).to_contain_text("待处理 1 条")
    screens.take(page, "改好、撤回以后")
    chat.wait_answered()
    answer = chat.answers.last.inner_text()
    assert "改之后" in answer
    assert "要撤回的" not in answer
    screens.take(page, "处理以后")
    assert said_by_user(lab, chat.thread)[1:] == ["回复的最后再加一句：改之后"]
    assert lab.pending(chat.thread) == []


@pytest.mark.case("RUN-P17")
def test_run_p17(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    chat = at_work(lab, ui, watch, "不等了", 90)
    page = chat.page
    chat.send("不用命令工具，只回复「甲」")
    chat.send("不用命令工具，只回复「乙」")
    chat.queued("「甲」").get_by_role("button", name="停止并发送").click()
    expect(chat.queue).to_contain_text("未发送 1 条", timeout=60_000)
    expect(chat.queued("「乙」")).to_be_visible()
    until(lambda: len(lab.runs(chat.thread)) == 2, 60, 1)
    chat.wait_answered()
    expect(chat.answers.last).to_contain_text("甲")
    expect(page.get_by_text("已取消").first).to_be_visible()
    screens.take(page, "停止并发送以后")
    chat.queued("「乙」").get_by_role("button", name="发送", exact=True).click()
    expect(chat.queue).to_have_count(0, timeout=30_000)
    chat.wait_answered(2)
    expect(chat.answers.last).to_contain_text("乙")
    screens.take(page, "发送第二条以后")
    statuses = [r["status"] for r in lab.runs(chat.thread)]
    assert statuses == ["cancelled", "succeeded", "succeeded"]
    assert lab.pending(chat.thread) == []
