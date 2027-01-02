from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path

import pytest
from atlas_itest.browser import PageProblems, Screens, button, dialog
from atlas_itest.kit import until
from conftest import (
    DEV,
    FIRST,
    PM,
    STANDARD,
    STEP_LIMIT_S,
    Lab,
    answers,
    decide,
    goto,
    hand_in,
    status,
    step,
    write,
)
from playwright.sync_api import Page, expect

Ui = Callable[[str, str], Page]
Watch = Callable[..., PageProblems]
AGENT_LIMIT_MS = STEP_LIMIT_S * 1000


def begin_in_page(page: Page) -> None:
    button(page, "开始第一步").click()
    page.wait_for_url(re.compile(r"/n/n1$"))


@pytest.mark.case("FLW-P01")
def test_flw_p01(lab: Lab, ui: Ui, watch: Watch, screens: Screens, tmp_path: Path) -> None:
    made = lab.setup()
    page = ui(PM, f"/projects/{made.project}")
    watch(page)
    button(page, "发起流程").first.click()
    box = dialog(page, "发起流程 ·")
    box.locator(".radio-card").filter(has_text=lab.named("标准流程")).click()
    box.get_by_placeholder("一句话说清要做什么").fill(lab.named("扫码登录"))
    button(box, "发起").click()
    page.wait_for_url(re.compile(r"/flows/[0-9a-f-]{36}$"))
    flow = page.url.rsplit("/", 1)[-1]
    expect(page.locator(".guide")).to_contain_text("上传参考资料")
    notes = tmp_path / "说明.md"
    notes.write_text("登录要支持扫码，老用户不受影响。\n")
    page.locator(".guide input[type='file']").set_input_files(notes)
    expect(page.locator(".guide")).to_contain_text("说明.md")
    screens.take(page, "发起以后")
    begin_in_page(page)
    status(page, "进行中")
    expect(answers(page).last).to_contain_text("需求整理好了", timeout=AGENT_LIMIT_MS)
    lab.worked(flow, "n1")
    screens.take(page, "产品助手自己做完了第一步")
    hand_in(page)
    status(page, "准出评审中")

    review = ui(DEV, f"/flows/{flow}/n/n1")
    watch(review)
    expect(review.locator(".reviewcard")).to_contain_text("需求.md")
    decide(review, "同意")
    status(review, "已准出")
    goto(lab, review, f"/flows/{flow}/n/n2")
    status(review, "准入评审中")
    screens.take(review, "第二步等准入")
    decide(review, "同意，开始这一步")
    expect(answers(review).last).to_contain_text("方案写好了", timeout=AGENT_LIMIT_MS)
    lab.worked(flow, "n2")
    hand_in(review)
    goto(lab, page, f"/flows/{flow}/n/n2")
    decide(page, "同意")
    goto(lab, page, f"/flows/{flow}")
    expect(page.get_by_text("流程完成了")).to_be_visible(timeout=30_000)
    expect(page.get_by_text("只能看不能改")).to_be_visible()
    screens.take(page, "流程完成了")
    goto(lab, page, f"/flows/{flow}/space")
    expect(page.get_by_text("文件只能看、不能改")).to_be_visible()
    expect(button(page, "上传资料")).to_have_count(0)
    goto(lab, page, f"/flows/{flow}/trace")
    trace = page.locator(".tline")
    for text in ("发起", "开始", "提交", "同意", "完成"):
        expect(trace).to_contain_text(text)
    screens.take(page, "记录")

    kept = lab.rows("SELECT * FROM tf_process WHERE uuid = %(p)s", p=flow)
    assert len(kept) == 1
    assert (kept[0]["status"], bool(kept[0]["finished_at"])) == ("completed", True)
    nodes = lab.table("tf_process_node", flow)
    assert [(n["status"], n["round"]) for n in nodes] == [("passed", 1)] * 2
    for node in ("n1", "n2"):
        assert [s["round"] for s in lab.by_node("tf_submission", flow, node)] == [1]
    orders = lab.orders(flow)
    assert [(o["node_id"], o["kind"], o["status"]) for o in orders] == [
        ("n1", "kickoff", "sent"),
        ("n2", "kickoff", "sent"),
    ]
    assert not any(o["last_error"] for o in orders)
    (space,) = lab.table("tf_flow_space", flow)
    assert space["status"] == "readonly"
    told = lab.rows(
        "SELECT content::text AS c FROM message WHERE thread_uuid = %(t)s AND kind = 'user'"
        " ORDER BY id LIMIT 1",
        "atlas",
        t=lab.node(flow, "n2")["session"]["thread_id"],
    )
    assert "需求.md" in told[0]["c"], "第二步的说明里没有上一步交付的文件"
    events = lab.api(PM).get(f"/teamflow/api/v1/processes/{flow}/events")
    kinds = [(e["type"], e["actor"]) for e in events]
    main = ["process.started", "node.started", "submission.created", "vote.cast"]
    assert [k for k, _ in kinds if k in main][:4] == main
    assert kinds[-1][0] == "process.completed"
    voters = [who for kind, who in kinds if kind == "vote.cast"]
    assert voters == [lab[DEV].id, lab[DEV].id, lab[PM].id]


@pytest.mark.case("FLW-P02")
def test_flw_p02(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    def make(name: str, role: str, by: str, file: str) -> dict:
        return step(name, role, [by], write(file, name, f"{name}做完了"))

    structure = {
        "roles": {"pm": "产品", "dev": "开发"},
        "flow": [
            {"type": "node", "id": "n1"},
            {"type": "parallel", "tracks": [{"nodes": ["n2"]}, {"nodes": ["n3"]}]},
            {"type": "node", "id": "n4"},
        ],
        "nodes": {
            "n1": make(FIRST, "pm", "dev", "需求.md"),
            "n2": make("编码", "dev", "pm", "编码.md"),
            "n3": make("测试用例", "pm", "dev", "测试用例.md"),
            "n4": make("验收", "pm", "dev", "验收.md"),
        },
        "form": {"fields": [], "rules": []},
    }
    made = lab.setup(structure)
    flow = lab.start(made, "并行")
    page = ui(PM, f"/flows/{flow}")
    watch(page)
    begin_in_page(page)
    lab.worked(flow, "n1")
    lab.deliver(flow, "n1", PM, "需求补充.md")
    lab.vote(flow, "n1", DEV)
    goto(lab, page, f"/flows/{flow}")
    until(lambda: {lab.node(flow, n)["status"] for n in ("n2", "n3")} == {"working"}, 60, 2)
    until(lambda: bool(lab.runs(flow, "n2")) and bool(lab.runs(flow, "n3")), 60, 2)
    page.reload()
    screens.take(page, "两步同时进行")
    lab.worked(flow, "n2")
    lab.deliver(flow, "n2", DEV, "编码补充.md")
    lab.vote(flow, "n2", PM)
    assert lab.node(flow, "n4")["status"] == "pending"
    lab.worked(flow, "n3")
    lab.deliver(flow, "n3", PM, "用例补充.md")
    lab.vote(flow, "n3", DEV)
    until(lambda: lab.node(flow, "n4")["status"] == "working", 60, 2)
    goto(lab, page, f"/flows/{flow}/n/n4")
    status(page, "进行中")
    lab.worked(flow, "n4")
    screens.take(page, "验收自动开始")
    nodes = {n["node_id"]: n for n in lab.table("tf_process_node", flow)}
    assert nodes["n4"]["round"] == 1
    assert nodes["n4"]["started_at"] > max(nodes[n]["started_at"] for n in ("n2", "n3"))
    orders = [o for o in lab.orders(flow) if o["node_id"] == "n4"]
    assert [(o["kind"], o["status"]) for o in orders] == [("kickoff", "sent")]
    told = lab.rows(
        "SELECT content::text AS c FROM message WHERE thread_uuid = %(t)s AND kind = 'user'"
        " ORDER BY id LIMIT 1",
        "atlas",
        t=lab.node(flow, "n4")["session"]["thread_id"],
    )[0]["c"]
    assert "编码补充.md" in told
    assert "用例补充.md" in told


@pytest.mark.case("FLW-P03")
def test_flw_p03(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    made = lab.setup()
    flow = lab.start(made, "指点")
    lab.begin(flow)
    lab.worked(flow, "n1")
    page, other = ui(PM, f"/flows/{flow}/n/n1"), ui(DEV, f"/flows/{flow}/n/n1")
    watch(page)
    watch(other)
    expect(answers(other).last).to_contain_text("需求整理好了")
    expect(other.get_by_text("你可以看，不能下指令")).to_be_visible()
    expect(other.get_by_placeholder(re.compile("下指令"))).to_have_count(0)
    said = "在 需求.md 末尾加一行「验收标准：扫码 3 秒内登录」，然后只回复「加好了」"
    page.get_by_placeholder(re.compile("下指令")).fill(said)
    page.get_by_role("button", name="发送", exact=True).click()
    expect(answers(page).last).to_contain_text("加好了", timeout=AGENT_LIMIT_MS)
    expect(answers(other).last).to_contain_text("加好了", timeout=20_000)
    screens.take(page, "接着改")
    screens.take(other, "别人只能看")
    lab.worked(flow, "n1", 2)
    button(page.locator(".stephead"), "工作空间").click()
    link = page.locator(".ant-drawer-open").get_by_text("需求.md").first
    expect(link).to_be_visible()
    with page.context.expect_page() as opened:
        link.click()
    viewer = opened.value
    expect(viewer.get_by_text("验收标准")).to_be_visible(timeout=20_000)
    screens.take(viewer, "改过的文件")
    human = [o for o in lab.orders(flow) if o["kind"] == "human"]
    assert [(o["status"], str(o["author"])) for o in human] == [("sent", lab[PM].id)]
    sessions = lab.by_node("tf_node_session", flow, "n1")
    assert [s["state"] for s in sessions] == ["active"]


@pytest.mark.case("FLW-P04")
def test_flw_p04(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    structure = {**STANDARD, "nodes": dict(STANDARD["nodes"])}
    long_text = "从 1 写到 400，每个数字单独一行，不要省略，不要用工具，全部写完再停。"
    structure["nodes"]["n2"] = {**structure["nodes"]["n2"], "instructions": long_text}
    made = lab.setup(structure, "你是测试助手，严格按收到的工作说明做，不提问。")
    flow = lab.start(made, "终止")
    lab.begin(flow)
    lab.worked(flow, "n1")
    lab.deliver(flow, "n1", PM, "需求补充.md")
    lab.vote(flow, "n1", DEV)
    lab.vote(flow, "n2", DEV)
    until(lambda: any(r["status"] == "running" for r in lab.runs(flow, "n2")), 60, 1)
    page = ui(PM, f"/flows/{flow}")
    watch(page)
    page.get_by_role("button", name="更多操作").click()
    page.get_by_role("menuitem", name="终止流程").click()
    box = dialog(page, "终止流程")
    box.get_by_placeholder("原因（可选）").fill(f"不做了 {lab.mark}")
    button(box, "终止").click()
    expect(page.get_by_text("流程已终止")).to_be_visible(timeout=30_000)
    screens.take(page, "已终止")
    until(lambda: lab.runs(flow, "n2")[-1]["status"] == "cancelled", 30, 1)
    work = ui(DEV, f"/flows/{flow}/n/n2")
    watch(work)
    expect(work.get_by_text("流程已终止，对话只能看")).to_be_visible()
    for name in ("提交评审", "提交结论"):
        expect(button(work, name)).to_have_count(0)
    screens.take(work, "第二步停下了")
    goto(lab, page, f"/flows/{flow}/space")
    expect(page.get_by_text("文件只能看、不能改")).to_be_visible()
    expect(button(page, "上传资料")).to_have_count(0)
    goto(lab, page, f"/flows/{flow}/trace")
    trace = page.locator(".tline")
    expect(trace).to_contain_text(f"不做了 {lab.mark}")
    expect(trace).to_contain_text(re.compile("甲产品.*终止", re.S))
    screens.take(page, "记录里有终止")
    (kept,) = lab.rows("SELECT * FROM tf_process WHERE uuid = %(p)s", p=flow)
    assert (kept["status"], bool(kept["finished_at"])) == ("terminated", True)
    states = lab.by_node("tf_node_session", flow, "n2")
    assert [s["state"] for s in states] == ["stopped"]
    rounds = [r for n in ("n1", "n2") for r in lab.by_node("tf_review_round", flow, n)]
    assert not [r for r in rounds if r["status"] == "open"]


@pytest.mark.case("FLW-P05")
def test_flw_p05(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    team = lab.team()
    template, project = lab.template(team), lab.project(team)
    other = lab.template(team, what="另一个流程")
    (one,) = lab.hire(team, lab.worker("产品助手"))
    for each in (template, other):
        lab.bind(project, each, pm=([PM], one), dev=([PM], one))
    api = lab.api(PM)
    flows = []
    for n in range(60):
        body = {
            "template_id": other if n % 10 == 0 else template,
            "title": f"{lab.mark} 第 {n + 1:02d} 条",
            "form": {},
        }
        flows.append(api.post(f"/teamflow/api/v1/projects/{project}/processes", body)["id"])
    waiting = flows[3:5]
    for flow in waiting:
        lab.begin(flow)
        lab.worked(flow, "n1")
        lab.deliver(flow, "n1", PM, "需求补充.md")
    page = ui(PM, f"/projects/{project}")
    watch(page)
    lines = page.locator("tbody tr.ant-table-row")
    expect(lines.first).to_be_visible()
    for n in (0, 1):
        expect(lines.nth(n)).to_contain_text("待你准出评审")
    expect(lines.nth(2)).not_to_contain_text("待你")
    screens.take(page, "等自己处理的在最前面")
    seen: list[str] = []
    turn = page.locator("li.ant-pagination-next")

    def shown() -> list[str]:
        return [re.search(r"第 \d\d 条", t).group() for t in lines.all_inner_texts()]

    while True:
        seen += shown()
        if turn.get_attribute("aria-disabled") == "true":
            break
        before = shown()
        turn.click()
        until(lambda old=before: shown() and not set(shown()) & set(old), 20, 0.2)
    assert len(seen) == 60
    assert len(set(seen)) == 60
    page.reload()
    page.get_by_placeholder("搜索标题").fill("第 07 条")
    expect(lines).to_have_count(1)
    page.get_by_placeholder("搜索标题").fill("")
    page.get_by_text("已完成", exact=True).click()
    expect(page.get_by_text("没有这类流程")).to_be_visible()
    page.get_by_text("进行中", exact=True).first.click()
    page.locator(".ant-select").filter(has_text="全部模板").click()
    popup = page.locator(".ant-select-dropdown:not(.ant-select-dropdown-hidden)").last
    popup.locator(".ant-select-item-option").filter(has_text=lab.named("另一个流程")).click()
    expect(lines).to_have_count(6)
    screens.take(page, "换一个模板")
    page.get_by_text("只看与我有关").click()
    expect(lines).to_have_count(6)
