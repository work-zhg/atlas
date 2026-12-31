from __future__ import annotations

import re
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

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
from atlas_itest.kit import until
from conftest import (
    ATLAS,
    BUILDER,
    MEMBER,
    MEMBER_2,
    NOTICES,
    TASKS,
    WORKER,
    ZONE,
    Agent,
    Chat,
    Gateway,
    Lab,
    clock,
    goto,
    history_item,
    new_chat,
)
from playwright.sync_api import Locator, Page, expect

Ui = Callable[[str, str], Page]
Watch = Callable[..., PageProblems]
RUN_LIMIT_MS = 300_000
SOON_MS = 90_000


def notify(title: str, key: str = "", done: str = "已通知") -> str:
    named = f"，标识填「{key}」" if key else ""
    return f"调用一次「通知我」：标题填「{title}」，正文填「测试」{named}。然后只回复「{done}」"


def bell(page: Page, unread: int) -> Locator:
    name = f"通知，{unread} 条未读" if unread else "通知"
    return page.locator("header").get_by_role("button", name=name, exact=True)


def tasks_waiting(page: Page) -> Locator:
    return page.locator("aside, nav").get_by_label(re.compile("个定时任务待处理$"))


def new_task(page: Page) -> None:
    button(page, "新建定时任务").click()
    blank = dialog(page, "选择模板").get_by_role("button").filter(has_text="空白任务")
    blank.click()
    page.wait_for_url(re.compile(r"/tasks/new\?template=blank"))
    expect(button(page, "保存并启用")).to_be_enabled()


def chosen(page: Page, label: str) -> Locator:
    title = page.locator(".ant-form-item-label").get_by_text(label, exact=True)
    return page.locator(".ant-form-item").filter(has=title).locator(".ant-select")


def pick_agent(page: Page, agent: Agent) -> None:
    box = chosen(page, "智能体")
    choose(page, box, agent.name, typed=agent.name)
    expect(box).to_contain_text(agent.name)


def pick_time(page: Page, kind: str) -> None:
    page.locator(".ant-segmented").get_by_text(kind, exact=True).click()


def type_time(page: Page, text: str) -> None:
    box = page.get_by_role("textbox", name="运行时间")
    box.fill(text)
    box.press("Enter")


def upcoming(page: Page) -> list[str]:
    line = page.locator("[class*='upcoming']")
    expect(line).to_be_visible()
    return line.locator("span").all_inner_texts()[1:]


def fire_rows(page: Page) -> Locator:
    return page.locator("tbody tr.ant-table-row")


def run_now(page: Page) -> None:
    button(page, "立即运行").click()
    toast(page, "已开始运行")


def card(page: Page, name: str) -> Locator:
    return page.get_by_role("article", name=name, exact=True)


def opened(lab: Lab, ui: Ui, who: str, task: str) -> Page:
    page = ui(who, f"/tasks/{task}")
    expect(button(page, "立即运行")).to_be_visible()
    return page


@pytest.mark.case("SCH-P01")
def test_sch_p01(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    agent = lab.agent("定时", WORKER)
    lab.without_tasks(MEMBER)
    page = ui(MEMBER, "/tasks")
    watch(page)
    new_task(page)
    name = lab.named("看待办")
    field(page, "名称").fill(name)
    pick_agent(page, agent)
    field(page, "指令").fill(notify("今天有 2 条待办"))
    pick_time(page, "仅一次")
    at = (datetime.now(ZoneInfo(ZONE)) + timedelta(minutes=3)).replace(second=0, microsecond=0)
    type_time(page, f"{at:%Y-%m-%d %H:%M}")
    expect(page.locator("[class*='upcoming'] > span")).to_have_count(2)
    expect(page.locator("[class*='upcoming']")).to_contain_text(f"{at:%H:%M}")
    screens.take(page, "填好了")
    button(page, "保存并启用").click()
    toast(page, "定时任务已创建")
    page.wait_for_url(re.compile(r"/tasks/[0-9a-f-]{36}$"))
    task = page.url.rsplit("/", 1)[1]
    expect(page.get_by_text(re.compile("^下次运行："))).to_contain_text(f"{at:%H:%M}")
    screens.take(page, "已创建")
    page.close()

    fire = lab.fired(task, limit_s=600)
    late = (fire["created_at"] - at).total_seconds()
    assert 0 <= late < 60, f"晚了 {late:.0f} 秒"
    page = ui(MEMBER, "/")
    watch(page)
    expect(bell(page, 1)).to_be_visible(timeout=SOON_MS)
    bell(page, 1).click()
    first = page.locator(".ant-popover:visible a").first
    expect(first).to_contain_text("今天有 2 条待办")
    expect(first).to_contain_text(name)
    screens.take(page, "铃铛")
    first.click()
    page.wait_for_url(re.compile(f"/chat/{fire['thread_uuid']}"))
    expect(page.get_by_text(f"定时任务：{name}")).to_be_visible()
    given = page.get_by_role("button", name="定时任务的指令")
    expect(given).to_have_attribute("aria-expanded", "false")
    notice = page.get_by_role("region", name="定时任务通知")
    expect(notice).to_contain_text("今天有 2 条待办")
    expect(notice).to_contain_text("运行结束后发送")
    expect(history_item(page, str(fire["thread_uuid"]))).to_have_count(0)
    screens.take(page, "这次运行的对话")
    assert lab.api(MEMBER).get(f"{NOTICES}/unread")["unread"] == 0
    page.get_by_text(f"定时任务：{name}").click()
    expect(fire_rows(page)).to_have_count(1)
    expect(fire_rows(page)).to_contain_text("已通知 1 条")
    expect(page.get_by_role("switch")).not_to_be_checked()
    screens.take(page, "运行记录")

    (kept,) = lab.rows("SELECT * FROM scheduled_task WHERE task_uuid = %(t)s", t=task)
    assert str(kept["user_uuid"]) == lab[MEMBER].id
    assert (kept["enabled"], kept["paused_because"], kept["next_at"]) == (False, "once_done", None)
    assert (fire["trigger"], fire["status"], fire["merged"]) == ("due", "done", 0)
    assert lab.fires(task)[0]["notified"] == 1
    (note,) = lab.notices(task)
    assert (note["kind"], str(note["user_uuid"])) == ("result", lab[MEMBER].id)
    assert note["sent_at"] and note["read_at"]
    (run,) = lab.runs(str(fire["thread_uuid"]))
    assert (run["status"], str(run["created_by_uuid"])) == ("succeeded", lab[MEMBER].id)


@pytest.mark.case("SCH-P02")
def test_sch_p02(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    agent = lab.agent("试运行", WORKER)
    lab.without_tasks(MEMBER)
    count = "SELECT count(*) AS n FROM notification WHERE user_uuid = %(u)s"
    before = lab.rows(count, u=lab[MEMBER].id)
    page = ui(MEMBER, "/tasks/new?template=blank")
    watch(page)
    name = lab.named("先试试")
    field(page, "名称").fill(name)
    pick_agent(page, agent)
    trial = page.get_by_role("complementary", name="试运行")
    said = []
    for turn, start in (("一", "开始试运行"), ("二", "再次试运行")):
        field(page, "指令").fill(notify(f"第{turn}次", done=f"第{turn}次好了"))
        button(page, start).click()
        notice = trial.get_by_role("region", name="定时任务通知")
        expect(notice).to_contain_text(f"第{turn}次", timeout=RUN_LIMIT_MS)
        expect(notice).to_contain_text("试运行，不发送")
        expect(trial.locator("[class*='prose']").last).to_contain_text(
            f"第{turn}次好了", timeout=SOON_MS
        )
        screens.take(page, f"第{turn}次试运行")
        said.append(trial.get_by_role("link", name="在新标签页打开").get_attribute("href"))
    assert said[0] != said[1]
    expect(bell(page, 0)).to_be_visible()
    button(page, "取消").click()
    leave = dialog(page, "离开这个页面？")
    screens.take(page, "没保存就离开")
    button(leave, "不保存，离开").click()
    page.wait_for_url(re.compile(r"/tasks$"))
    expect(page.get_by_text(name)).to_have_count(0)

    until(lambda: {f["status"] for f in trials(lab, agent)} == {"done"}, 60, 2)
    fires = trials(lab, agent)
    assert [(f["trigger"], f["task_uuid"], f["notified"], f["thread"]) for f in fires] == [
        ("try", None, 0, "preview")
    ] * 2
    for fire in fires:
        expect(history_item(page, str(fire["thread_uuid"]))).to_have_count(0)
    assert lab.rows("SELECT 1 FROM scheduled_task WHERE name = %(n)s", n=name) == []
    assert lab.rows(count, u=lab[MEMBER].id) == before


def trials(lab: Lab, agent: Agent) -> list[dict[str, Any]]:
    return lab.rows(
        "SELECT f.*, t.status AS thread FROM scheduled_task_fire f"
        " JOIN thread t ON t.thread_uuid = f.thread_uuid"
        " WHERE t.agent_uuid = %(a)s ORDER BY f.id",
        a=agent.id,
    )


def writing_task(lab: Lab, what: str, in_min: int = 720) -> str:
    agent = lab.agent("手动定时", WORKER, ["filesystem"], mode="manual")
    lab.without_tasks(MEMBER)
    text = f"写一个文件 {lab.mark}.txt，内容是「一」，然后只回复「写好了」"
    return lab.task(MEMBER, agent, what, text, in_min)


def stopped(page: Page) -> Locator:
    banner = page.locator(".ant-alert").filter(has_text="的运行待处理")
    expect(banner).to_be_visible(timeout=RUN_LIMIT_MS)
    return banner


@pytest.mark.case("SCH-P03")
def test_sch_p03(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    task = writing_task(lab, "写文件")
    name = lab.named("写文件")
    page = opened(lab, ui, MEMBER, task)
    watch(page)
    run_now(page)
    expect(button(page, "立即运行")).to_be_disabled()
    banner = stopped(page)
    expect(tasks_waiting(page)).to_have_text("1", timeout=SOON_MS)
    expect(bell(page, 1)).to_be_visible(timeout=SOON_MS)
    screens.take(page, "停下来等人")
    goto(lab, page, "/notifications")
    expect(card(page, name)).to_contain_text("待处理")
    screens.take(page, "待处理的通知")
    goto(lab, page, f"/tasks/{task}")
    button(banner, "处理").click()
    page.wait_for_url(re.compile("/chat/"))
    chat = Chat(page)
    button(chat.approvals.first, "批准执行").click()
    chat.wait_answered()
    expect(chat.answers.last).to_contain_text("写好了")
    fire = lab.fired(task)
    goto(lab, page, f"/tasks/{task}")
    expect(fire_rows(page)).to_contain_text("已通知 1 条")
    expect(page.locator(".ant-alert").filter(has_text="的运行待处理")).to_have_count(0)
    expect(tasks_waiting(page)).to_have_count(0, timeout=SOON_MS)
    screens.take(page, "处理完")
    goto(lab, page, "/notifications")
    expect(card(page, name)).to_contain_text("已处理")

    assert (fire["trigger"], fire["status"]) == ("manual", "done")
    (kept,) = lab.approvals(str(fire["run_uuid"]))
    assert (kept["status"], str(kept["decided_by_uuid"])) == ("approved", lab[MEMBER].id)
    (note,) = lab.notices(task)
    assert note["kind"] == "waiting"
    assert note["settled_at"]


@pytest.mark.case("SCH-P04")
def test_sch_p04(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    task = writing_task(lab, "又到点了", in_min=4)
    page = opened(lab, ui, MEMBER, task)
    watch(page)
    run_now(page)
    banner = stopped(page)
    first = lab.fires(task)[0]
    skipped = lab.fired(task, 2, 360)
    page.reload()
    expect(fire_rows(page)).to_have_count(2)
    expect(fire_rows(page).first).to_contain_text("已跳过")
    expect(fire_rows(page).first).to_contain_text("上一次运行待处理")
    screens.take(page, "跳过的这次")
    button(banner, "取消这次运行").click()
    button(page.locator(".ant-modal-confirm").last, "取消这次运行").click()
    expect(banner).to_have_count(0, timeout=SOON_MS)
    expect(fire_rows(page).last).to_contain_text("已取消")
    screens.take(page, "取消以后")
    run_now(page)
    stopped(page)
    third = lab.fires(task)[2]

    kept = [f["status"] for f in lab.fires(task)]
    assert kept == ["cancelled", "skipped", "waiting"]
    assert third["trigger"] == "manual"
    assert (skipped["reason"], skipped["thread_uuid"], skipped["run_uuid"]) == (
        "waiting",
        None,
        None,
    )
    (run,) = lab.runs(str(first["thread_uuid"]))
    assert run["status"] == "cancelled"
    assert [n["kind"] for n in lab.notices(task)] == ["waiting", "waiting"]
    assert [bool(n["settled_at"]) for n in lab.notices(task)] == [True, False]
    lab.without_tasks(MEMBER)


@pytest.mark.case("SCH-P05")
def test_sch_p05(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    agent = lab.agent("只说一次", WORKER)
    lab.without_tasks(MEMBER)
    task = lab.task(MEMBER, agent, "看订单", notify("订单有变化", "订单 1001", "看过了"))
    page = opened(lab, ui, MEMBER, task)
    watch(page)
    run_now(page)
    expect(fire_rows(page).first).to_contain_text("已通知 1 条", timeout=RUN_LIMIT_MS)
    expect(button(page, "立即运行")).to_be_enabled()
    run_now(page)
    expect(fire_rows(page)).to_have_count(2)
    expect(fire_rows(page).first).to_contain_text("已完成", timeout=RUN_LIMIT_MS)
    screens.take(page, "两次运行")
    page.locator(".ant-segmented").get_by_text("有通知", exact=True).click()
    expect(fire_rows(page)).to_have_count(1)
    expect(fire_rows(page)).to_contain_text("已通知 1 条")
    second = lab.fires(task)[1]
    goto(lab, page, f"/chat/{second['thread_uuid']}")
    expect(page.get_by_role("region", name="定时任务通知")).to_contain_text("已通知过，不重复发送")
    screens.take(page, "第二次的对话")

    assert [(f["status"], f["notified"]) for f in lab.fires(task)] == [("done", 1), ("done", 0)]
    told = "SELECT key FROM scheduled_task_told WHERE task_uuid = %(t)s"
    assert lab.rows(told, t=task) == [{"key": "订单 1001"}]
    assert [n["kind"] for n in lab.notices(task)] == ["result"]


@pytest.mark.case("SCH-P06")
def test_sch_p06(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    lab.without_tasks(MEMBER)
    agent = lab.agent("会拟任务", "你是测试助手。用户要定时做的事，都用工具拟成定时任务。")
    chat = new_chat(lab, ui, MEMBER, agent)
    page = chat.page
    watch(page)
    name = lab.named("整理邮件")
    chat.send(f"以后每个工作日早上 9 点帮我整理昨天的邮件，任务名用「{name}」")
    offer = page.get_by_role("region", name="定时任务草稿")
    expect(offer).to_contain_text(name, timeout=RUN_LIMIT_MS)
    for said in ("待确认", "09:00", "下次运行", agent.name, "站内"):
        expect(offer).to_contain_text(said)
    screens.take(page, "草稿")
    button(offer, "暂不创建").click()
    expect(page.get_by_text(f"未创建定时任务「{name}」")).to_be_visible()
    page.get_by_text("重新打开", exact=True).click()
    button(offer, "创建").click()
    done = page.get_by_role("region", name="定时任务").filter(has_text="已创建定时任务")
    expect(done).to_contain_text(name)
    expect(done).to_contain_text("下次运行")
    until(lambda: lab.runs(chat.thread)[-1]["status"] == "succeeded", 120, 2)
    page.reload()
    expect(done).to_be_visible()
    expect(button(page, "创建")).to_have_count(0)
    screens.take(page, "创建以后")
    page.get_by_role("link", name="查看任务").click()
    page.wait_for_url(re.compile(r"/tasks/[0-9a-f-]{36}$"))
    expect(page.get_by_text(re.compile("^每个?工作日 09:00$"))).to_be_visible()

    (kept,) = lab.rows("SELECT * FROM scheduled_task WHERE name = %(n)s", n=name)
    (made,) = [
        e["data"]["artifact"]["task_draft"]
        for r in lab.runs(chat.thread)
        for e in lab.events(r["uuid"], "tool.completed")
        if (e["data"].get("artifact") or {}).get("task_draft")
    ]
    assert str(kept["task_uuid"]) == made["id"]
    assert kept["instructions"] == made["instructions"]
    assert (kept["enabled"], str(kept["agent_uuid"])) == (True, agent.id)
    assert kept["next_at"]
    lab.without_tasks(MEMBER)


@pytest.mark.case("SCH-P07")
def test_sch_p07(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    lab.without_tasks(MEMBER)
    agent = lab.agent("改成定时")
    thread = lab.chatted(MEMBER, agent, "只回复收到")
    page = ui(MEMBER, f"/chat/{thread}")
    watch(page)
    more = page.locator("section header").get_by_role("button", name="更多", exact=True)
    more.click()
    menu_item(page, "设为定时任务").click()
    page.wait_for_url(re.compile(r"/tasks/new\?draft="))
    expect(field(page, "指令")).to_have_value("只回复收到")
    expect(chosen(page, "智能体")).to_contain_text(agent.name)
    screens.take(page, "带过来的内容")
    draft = page.url.split(lab.config.base_url)[1].removeprefix("/atlas-ui")
    name = lab.named("每天收到")
    field(page, "名称").fill(name)
    button(page, "保存并启用").click()
    toast(page, "定时任务已创建")
    page.wait_for_url(re.compile(r"/tasks/[0-9a-f-]{36}$"))
    task = page.url.rsplit("/", 1)[1]
    expect(page.get_by_role("heading", name=name)).to_be_visible()
    other = ui(MEMBER, draft)
    expect(other.get_by_text("草稿已失效，请在对话中重新打开")).to_be_visible()
    screens.take(other, "草稿失效")
    run_now(page)
    fire = lab.fired(task)
    goto(lab, page, f"/chat/{fire['thread_uuid']}")
    expect(page.get_by_text(f"定时任务：{name}")).to_be_visible()
    more.click()
    expect(menu_item(page, "重命名")).to_be_visible()
    expect(menu_item(page, "设为定时任务")).to_have_count(0)

    (kept,) = lab.rows("SELECT * FROM scheduled_task WHERE task_uuid = %(t)s", t=task)
    assert (kept["name"], kept["instructions"], kept["enabled"]) == (name, "只回复收到", True)


@pytest.mark.case("SCH-P08")
def test_sch_p08(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    page = ui(MEMBER, "/tasks/new?template=blank")
    watch(page, r"POST .*/scheduled-tasks 返回 400")
    name = lab.named("各种时间")
    field(page, "名称").fill(name)
    field(page, "指令").fill("回复「收到」")
    for kind, count in (
        ("按间隔", 5),
        ("每天", 5),
        ("每周", 5),
        ("每月", 5),
        ("仅一次", 1),
        ("Cron", 5),
    ):
        pick_time(page, kind)
        expect(page.locator("[class*='upcoming'] > span")).to_have_count(count + 1)
        shown = upcoming(page)
        print(kind, shown)
        assert len(set(shown)) == count
        screens.take(page, kind)
    page.get_by_role("textbox", name="Cron 表达式").fill("0 9 *")
    expect(page.get_by_text(re.compile("^Cron 表达式不对，要写成五段"))).to_be_visible()
    pick_time(page, "仅一次")
    past = datetime.now(ZoneInfo(ZONE)) - timedelta(minutes=5)
    type_time(page, f"{past:%Y-%m-%d %H:%M}")
    expect(page.get_by_text("所选时间已过，不会再运行")).to_be_visible()
    pick_time(page, "按间隔")
    page.get_by_role("spinbutton", name="间隔分钟数").fill("1")
    wrong = page.get_by_text("最短每 5 分钟运行一次")
    expect(wrong.first).to_be_visible()
    screens.take(page, "太频繁")
    button(page, "保存并启用").click()
    toast(page, "最短每 5 分钟运行一次")
    expect(field(page, "名称")).to_have_value(name)

    api = lab.api(MEMBER)
    often = {"kind": "interval", "minutes": 1, "start": "09:00", "end": "18:00", "weekdays": [1]}
    assert api.post(f"{TASKS}/preview", {"time": often})["wrong"]
    agent = api.get(f"{ATLAS}/agents", limit=1)["data"][0]["id"]
    body = {"name": name, "agent_id": agent, "instructions": "一", "time": often}
    assert api.refusal("POST", TASKS, body) == (400, "INVALID_TASK_TIME")
    assert lab.rows("SELECT 1 FROM scheduled_task WHERE name = %(n)s", n=name) == []


@pytest.mark.case("SCH-P09")
def test_sch_p09(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    agent = lab.agent("改来改去", WORKER)
    lab.without_tasks(MEMBER)
    task = lab.task(MEMBER, agent, "原来的", notify("有结果"))
    lab.api(MEMBER).post(f"{TASKS}/{task}/run")
    fire = lab.fired(task)
    before = lab.api(MEMBER).get(f"{TASKS}/{task}")
    page = opened(lab, ui, MEMBER, task)
    watch(page)
    button(page, "编辑").click()
    page.wait_for_url(re.compile("/edit$"))
    name, at = lab.named("改过的"), clock(300)
    field(page, "名称").fill(name)
    type_time(page, at)
    button(page, "保存").click()
    toast(page, "已保存")
    expect(page.get_by_role("heading", name=name)).to_be_visible()
    expect(page.get_by_text(re.compile("^下次运行："))).to_contain_text(at)
    after = lab.api(MEMBER).get(f"{TASKS}/{task}")
    assert after["workspace_dir"] == before["workspace_dir"]
    assert after["next_at"] != before["next_at"]
    enabled = page.get_by_role("switch")
    enabled.click()
    expect(enabled).not_to_be_checked()
    expect(page.get_by_text(re.compile("^下次运行："))).to_have_count(0)
    enabled.click()
    expect(enabled).to_be_checked()
    expect(page.get_by_text(re.compile("^下次运行："))).to_be_visible()
    page.get_by_role("button", name="更多操作").click()
    menu_item(page, "复制").click()
    page.wait_for_url(lambda url: "/tasks/" in url and task not in url)
    copied = page.url.rsplit("/", 1)[1]
    expect(page.get_by_role("heading", name=f"{name}（副本）")).to_be_visible()
    expect(page.get_by_role("switch")).not_to_be_checked()
    screens.take(page, "复制出来的")
    goto(lab, page, f"/tasks/{task}")
    page.get_by_role("button", name="更多操作").click()
    menu_item(page, "删除").click()
    sure = page.locator(".ant-modal-confirm").last
    expect(sure).to_contain_text("已有的对话、通知和文件保留")
    button(sure, "删除").click()
    page.wait_for_url(re.compile(r"/tasks$"))
    expect(row(page, f"{name}（副本）")).to_be_visible()
    expect(fire_rows(page)).to_have_count(1)
    screens.take(page, "删除以后的列表")
    goto(lab, page, f"/chat/{fire['thread_uuid']}")
    expect(page.get_by_text("定时任务（已删除）")).to_be_visible()
    expect(page.get_by_role("region", name="定时任务通知")).to_contain_text("有结果")
    screens.take(page, "以前的对话")
    goto(lab, page, "/notifications")
    expect(card(page, lab.named("原来的"))).to_contain_text("有结果")

    kept = "SELECT * FROM scheduled_task WHERE task_uuid = %(t)s"
    assert lab.rows(kept, t=task) == []
    (copy,) = lab.rows(kept, t=copied)
    assert (copy["enabled"], copy["paused_because"], copy["next_at"]) == (False, "owner", None)
    assert copy["workspace_dir"] != before["workspace_dir"]
    assert lab.rows("SELECT status FROM thread WHERE thread_uuid=%(t)s", t=fire["thread_uuid"]) == [
        {"status": "active"}
    ]
    notes = "SELECT kind FROM notification WHERE source_uuid = %(f)s"
    assert lab.rows(notes, f=fire["fire_uuid"]) == [{"kind": "result"}]


@pytest.mark.case("SCH-P10")
def test_sch_p10(lab: Lab, ui: Ui, watch: Watch, screens: Screens, gateway: Gateway) -> None:
    secret = f"demo_{lab.mark}_secret"
    broken = gateway.model("密钥错误", secret)
    agent = lab.agent("会失败")
    gateway.allow(agent, [lab.config.chat_model, broken])
    lab.without_tasks(MEMBER)
    task = lab.task(MEMBER, agent, "会失败", "回复「收到」", model=broken)
    name = lab.named("会失败")
    page = opened(lab, ui, MEMBER, task)
    watch(page)
    for turn in (1, 2):
        run_now(page)
        expect(fire_rows(page)).to_have_count(turn)
        expect(fire_rows(page).first).to_contain_text("失败", timeout=RUN_LIMIT_MS)
        expect(button(page, "立即运行")).to_be_enabled(timeout=SOON_MS)
    said = page.locator("main").inner_text()
    for hidden in (secret, "Unauthorized", "Traceback"):
        assert hidden not in said, f"页面上出现了 {hidden}"
    screens.take(page, "失败两次")
    goto(lab, page, "/notifications")
    expect(card(page, name)).to_have_count(1)
    expect(card(page, name)).to_contain_text("失败")
    screens.take(page, "只有一条通知")
    goto(lab, page, f"/tasks/{task}/edit")
    choose(page, chosen(page, "模型"), "跟随智能体")
    button(page, "保存").click()
    toast(page, "已保存")
    run_now(page)
    expect(fire_rows(page).first).to_contain_text("已完成", timeout=RUN_LIMIT_MS)
    goto(lab, page, "/notifications")
    expect(card(page, name)).to_contain_text("已恢复")
    screens.take(page, "恢复以后")

    assert [f["status"] for f in lab.fires(task)] == ["failed", "failed", "done"]
    (note,) = lab.notices(task)
    assert note["kind"] == "failed"
    assert note["settled_at"]
    kept = "SELECT failed_notice_uuid FROM scheduled_task WHERE task_uuid = %(t)s"
    assert lab.rows(kept, t=task) == [{"failed_notice_uuid": None}]


@pytest.mark.case("SCH-P11")
def test_sch_p11(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    agent = lab.agent("要归档")
    lab.without_tasks(MEMBER)
    task = lab.task(MEMBER, agent, "没了智能体", "回复「收到」")
    name = lab.named("没了智能体")
    page = opened(lab, ui, MEMBER, task)
    watch(page, r"/agents/[0-9a-f-]+ 返回 404", r"/enable 返回 4\d\d")
    lab.api(BUILDER).delete(f"{ATLAS}/agents/{agent.id}")
    run_now(page)
    expect(fire_rows(page)).to_contain_text("未能开始", timeout=SOON_MS)
    banner = page.locator(".ant-alert").filter(has_text="任务已暂停")
    expect(banner).to_contain_text("智能体已停用或删除")
    enabled = page.get_by_role("switch")
    expect(enabled).not_to_be_checked()
    expect(page.get_by_text(re.compile("^下次运行："))).to_have_count(0)
    screens.take(page, "自动暂停")
    enabled.click()
    expect(page.locator(".ant-message-error").first).to_be_visible()
    screens.take(page, "启用不了")
    expect(enabled).not_to_be_checked()
    goto(lab, page, "/notifications")
    note = card(page, name)
    expect(note).to_contain_text("已暂停")
    screens.take(page, "暂停的通知")
    button(note, "查看任务").click()
    page.wait_for_url(re.compile(f"/tasks/{task}"))

    (kept,) = lab.rows("SELECT * FROM scheduled_task WHERE task_uuid = %(t)s", t=task)
    assert (kept["enabled"], kept["paused_because"], kept["next_at"]) == (False, "agent_gone", None)
    (fire,) = lab.fires(task)
    assert (fire["status"], fire["reason"], fire["run_uuid"]) == ("not_started", "agent_gone", None)
    (sent,) = lab.notices(task)
    assert (sent["kind"], sent["thread_uuid"]) == ("paused", None)


@pytest.mark.case("SCH-P12")
def test_sch_p12(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    lab.without_tasks(MEMBER_2)
    api = lab.api(MEMBER_2)
    plain = lab.agent("发通知", WORKER, readers=(MEMBER_2,))
    manual = lab.agent("等人", WORKER, ["filesystem"], mode="manual", readers=(MEMBER_2,))
    write = f"写一个文件 {lab.mark}.txt，内容是「一」，然后只回复「写好了」"
    tasks = [
        lab.task(MEMBER_2, plain, "结果一", notify("第一条")),
        lab.task(MEMBER_2, plain, "结果二", notify("第二条")),
        lab.task(MEMBER_2, manual, "等处理", write),
    ]
    for task in tasks:
        api.post(f"{TASKS}/{task}/run")
    until(lambda: api.get(f"{NOTICES}/unread")["unread"] == len(tasks), 300, 3)
    page = ui(MEMBER_2, "/notifications")
    watch(page)
    expect(bell(page, 3)).to_be_visible()
    cards = page.get_by_role("article")
    shown = page.locator(".ant-segmented")
    shown.get_by_text("待处理", exact=True).click()
    expect(card(page, lab.named("等处理"))).to_be_visible()
    expect(cards.filter(has=button(page, "标为已读"))).to_have_count(1)
    expect(button(card(page, lab.named("等处理")), "处理")).to_be_visible()
    screens.take(page, "待处理")
    shown.get_by_text("未读", exact=True).click()
    expect(cards).to_have_count(3)
    button(card(page, lab.named("结果一")), "标为已读").click()
    expect(cards).to_have_count(2)
    expect(bell(page, 2)).to_be_visible()
    screens.take(page, "少了一条未读")
    button(page, "全部标为已读").click()
    expect(cards).to_have_count(0)
    expect(bell(page, 0)).to_be_visible()
    page.reload()
    expect(bell(page, 0)).to_be_visible()
    expect(page.locator("[data-unread]")).to_have_count(0)
    screens.take(page, "全部已读")

    notes = [n for task in tasks for n in lab.notices(task)]
    assert sorted(n["kind"] for n in notes) == ["result", "result", "waiting"]
    assert all(n["read_at"] for n in notes)
    lab.without_tasks(MEMBER_2)


@pytest.mark.case("SCH-P13")
def test_sch_p13(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    page = ui(MEMBER_2, "/me?tab=notifications")
    watch(page)
    kept = "SELECT quiet_hours FROM reminder_setting WHERE user_uuid = %(u)s"
    quiet = page.get_by_role("switch", name="免打扰")
    expect(page.get_by_text("始终开启", exact=True)).to_be_visible()
    accounts = lab.api(MEMBER_2).get("/message/v1/me/accounts")
    print(f"企业接的渠道：{accounts}")
    linked = page.get_by_text("未绑定", exact=True)
    expect(linked).to_have_count(sum(not a["linked"] for a in accounts))
    if quiet.is_checked():
        quiet.click()
        expect(quiet).not_to_be_checked()
    quiet.click()
    expect(quiet).to_be_checked()
    page.reload()
    expect(quiet).to_be_checked()
    screens.take(page, "免打扰开着")
    assert lab.rows(kept, u=lab[MEMBER_2].id) == [
        {"quiet_hours": {"start": "22:00", "end": "08:00"}}
    ]
    goto(lab, page, "/tasks/new?template=blank")
    inside = page.get_by_role("checkbox", name="站内")
    expect(inside).to_be_checked()
    expect(inside).to_be_disabled()
    expect(page.get_by_text("22:00–08:00")).to_be_visible()
    screens.take(page, "新建时看到的")
    goto(lab, page, "/me?tab=notifications")
    quiet.click()
    expect(quiet).not_to_be_checked()
    page.reload()
    expect(quiet).not_to_be_checked()
    assert lab.rows(kept, u=lab[MEMBER_2].id) == [{"quiet_hours": None}]


@pytest.mark.case("SCH-P14")
def test_sch_p14(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    agent = lab.agent("日报")
    lab.without_tasks(MEMBER)
    rules = {"channels": [], "on_failed": True, "every_run": True}
    task = lab.task(MEMBER, agent, "日报", "回复「今天一切正常」", notice=rules)
    page = opened(lab, ui, MEMBER, task)
    watch(page)
    run_now(page)
    expect(fire_rows(page)).to_contain_text("已通知 1 条", timeout=RUN_LIMIT_MS)
    goto(lab, page, "/notifications")
    note = card(page, lab.named("日报"))
    expect(note).to_contain_text("结果")
    expect(note).to_contain_text("今天一切正常")
    screens.take(page, "每次都发的摘要")
    (sent,) = lab.notices(task)
    assert sent["kind"] == "result"
    assert sent["sent_at"]


@pytest.mark.case("SCH-P15")
def test_sch_p15(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    agent = lab.agent("很多任务", readers=(MEMBER_2,))
    lab.without_tasks(MEMBER_2)
    enabled = "SELECT 1 FROM scheduled_task WHERE user_uuid = %(u)s AND enabled"
    limit = 20
    made = [lab.task(MEMBER_2, agent, f"第{n}个", "回复「收到」") for n in range(1, limit + 1)]
    extra = lab.task(MEMBER_2, agent, "多出来的", "回复「收到」", enabled=False)
    api = lab.api(MEMBER_2)
    assert api.refusal("POST", f"{TASKS}/{extra}/enable") == (409, "TOO_MANY_TASKS")
    page = ui(MEMBER_2, f"/tasks/{extra}")
    watch(page, r"/enable 返回 409")
    turn_on = page.get_by_role("switch")
    turn_on.click()
    toast(page, f"最多同时启用 {limit} 个定时任务")
    expect(turn_on).not_to_be_checked()
    screens.take(page, "到了上限")
    goto(lab, page, f"/tasks/{made[0]}")
    turn_on.click()
    expect(turn_on).not_to_be_checked()
    goto(lab, page, f"/tasks/{extra}")
    turn_on.click()
    expect(turn_on).to_be_checked()
    assert len(lab.rows(enabled, u=lab[MEMBER_2].id)) == limit
    lab.without_tasks(MEMBER_2)
