from __future__ import annotations

import csv
import io
import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from atlas_itest.api import ApiError
from atlas_itest.browser import (
    PageProblems,
    Screens,
    button,
    choose,
    dialog,
    field,
    row,
    row_action,
    toast,
)
from atlas_itest.kit import until
from conftest import BUILDER, MEMBER, MEMBER_2, Agent, Lab, confirm, goto, new_chat
from playwright.sync_api import Locator, Page, expect

Ui = Callable[[str, str], Page]
Watch = Callable[..., PageProblems]
KB = "/knowledge/v1"
KB_DB = "atlas_knowledge"
INDEX_LIMIT_S = 180
RULES = """# 员工制度

## 第一章 总则

本制度适用于全体正式员工，由人力资源部负责解释。

## 第二章 考勤

工作日上午九点到岗，迟到三次记一次旷工。考勤记录每月五日前核对。

## 第三章 休假

入职满一年的员工每年有年假 7 天，需要提前三个工作日申请。申请编号示例是 HR-2024-017。

## 第四章 报销

差旅费在返回后十个工作日内提交，凭发票报销，住宿标准每晚四百元。

## 第五章 离职

提前三十天书面提出，办完交接以后结清工资。
"""


@dataclass(frozen=True)
class Base:
    set_id: str
    set_name: str
    id: str
    name: str


@dataclass
class Shelf:
    lab: Lab
    folder: Path

    def base(self, what: str = "制度库", visibility: str = "private") -> Base:
        api = self.lab.api(BUILDER)
        named = self.lab.named
        made = api.post(
            f"{KB}/knowledge-sets",
            {
                "name": named(f"集{what}")[:40],
                "description": "员工制度，回答休假、报销、考勤的问题",
            },
        )
        body = {
            "name": named(what),
            "description": "员工制度",
            "set_id": made["id"],
            "visibility": visibility,
            "doc_form": "hierarchical_model",
        }
        ds = api.post(f"{KB}/datasets", body)
        return Base(made["id"], made["name"], ds["id"], ds["name"])

    def file(self, name: str, content: str | bytes) -> Path:
        path = self.folder / name
        path.write_bytes(content.encode() if isinstance(content, str) else content)
        return path

    def upload(self, base: Base, *files: Path) -> list[str]:
        found = self.lab.api(BUILDER).call(
            "POST",
            f"{KB}/datasets/{base.id}/documents",
            files=[("files", (f.name, f.read_bytes())) for f in files],
            data={"doc_form": "hierarchical_model", "process_rule": '{"mode": "hierarchical"}'},
        )
        ids = [d["id"] for d in found["documents"]]
        until(lambda: all(self.doc(i)["indexing_status"] == "completed" for i in ids), 180, 2)
        return ids

    def doc(self, each: str) -> dict[str, Any]:
        (found,) = self.docs(each)
        return found

    def docs(self, *each: str) -> list[dict[str, Any]]:
        return self.lab.rows(
            "SELECT * FROM kb_document WHERE uuid::text = ANY(%(d)s) ORDER BY id",
            KB_DB,
            d=list(each),
        )

    def named_docs(self, base: Base) -> dict[str, dict[str, Any]]:
        rows = self.lab.rows(
            "SELECT * FROM kb_document WHERE dataset_uuid = %(d)s", KB_DB, d=base.id
        )
        return {r["name"]: r for r in rows}

    def count(self, table: str, doc: str) -> int:
        (found,) = self.lab.rows(
            f"SELECT count(*) AS n FROM {table} WHERE document_uuid = %(d)s", KB_DB, d=doc
        )
        return found["n"]

    def hits(self, who: str, base: Base, query: str) -> tuple[int, str]:
        config = self.lab.api(BUILDER).get(f"{KB}/datasets/{base.id}")["retrieval_config"]
        return self.lab.api(who).refusal(
            "POST",
            f"{KB}/datasets/{base.id}/hit-testing",
            {"query": query, "retrieval_config": config},
        )


@pytest.fixture
def shelf(lab: Lab, tmp_path: Path) -> Shelf:
    return Shelf(lab, tmp_path)


def choose_files(page: Page, files: list[Path]) -> Locator:
    drawer = page.locator(".ant-drawer-open").filter(has_text="分段规则").last
    expect(drawer).to_be_visible()
    drawer.locator(".ant-upload-drag input[type='file']").set_input_files(files)
    return drawer


def upload_here(page: Page, *files: Path) -> None:
    drawer = choose_files(page, list(files))
    button(drawer, "开始处理").click()


def wait_ready(page: Page, name: str, limit_s: int = INDEX_LIMIT_S) -> Locator:
    line = row(page, name)
    expect(line).to_contain_text("可用", timeout=limit_s * 1000)
    return line


def test_query(page: Page, query: str, method: str = "") -> Locator:
    page.get_by_role("tab", name="检索测试").click()
    panel = page.locator(".ant-tabs-tabpane-active")
    if method:
        panel.locator(".ant-radio-wrapper").filter(has_text=method).first.click()
    panel.get_by_placeholder("输入一个用户可能问的问题").fill(query)
    with page.expect_response(re.compile("/hit-testing"), timeout=60_000):
        panel.locator("button.ant-btn-primary.ant-btn-block").click()
    expect(panel.locator(".ant-btn-loading")).to_have_count(0)
    expect(panel.get_by_text(re.compile(r"个分段 · |没有命中任何分段"))).to_be_visible(
        timeout=60_000
    )
    return panel.locator("div[style*='border-radius: 6px']")


test_query.__test__ = False  # type: ignore[attr-defined]


@pytest.mark.case("KNB-P01")
def test_knb_p01(lab: Lab, ui: Ui, watch: Watch, screens: Screens, shelf: Shelf) -> None:
    page = ui(BUILDER, "/knowledge")
    watch(page)
    button(page, "新建知识集").first.click()
    box = dialog(page, "新建知识集")
    set_name = lab.named("人事")
    field(box, "名称").fill(set_name)
    box.locator("textarea").fill("员工制度，回答休假、报销、考勤的问题")
    box.locator(".ant-modal-footer .ant-btn-primary").click()
    page.wait_for_url(re.compile("/knowledge/sets/"))
    button(page, "新建知识库").click()
    box = dialog(page, re.compile("里新建知识库"))
    name = lab.named("员工手册")
    field(box, "名称").fill(name)
    button(box, "创建并上传文档").click()
    page.wait_for_url(re.compile(r"/knowledge/[0-9a-f-]{36}"))
    base = Base("", set_name, re.search(r"/knowledge/([0-9a-f-]{36})", page.url)[1], name)  # type: ignore[index]
    source = shelf.file(f"员工制度-{lab.mark}.md", RULES)
    drawer = choose_files(page, [source])
    button(drawer, "预览分段").click()
    expect(drawer.get_by_text(re.compile(r"预计切成 \d+ 节"))).to_be_visible(timeout=60_000)
    screens.take(page, "预览分段")
    button(drawer, "开始处理").click()
    toast(page, "已提交 1 份文档")
    line = wait_ready(page, source.name)
    screens.take(page, "入库完成")

    line.get_by_role("link").click()
    page.wait_for_url(re.compile("/documents/"))
    for chapter in ("总则", "考勤", "休假", "报销", "离职"):
        expect(page.locator(".ant-tag-blue").filter(has_text=chapter).first).to_be_visible()
    screens.take(page, "分段")
    goto(lab, page, f"/knowledge/{base.id}")
    found = test_query(page, "年假有几天")
    first = found.first
    expect(first).to_contain_text("年假 7 天")
    expect(first.locator(".ant-tag-blue").first).to_contain_text("休假")
    screens.take(page, "检索测试")

    (doc,) = shelf.named_docs(base).values()
    assert (doc["indexing_status"], doc["enabled"], doc["error"]) == ("completed", True, None)
    assert doc["completed_at"]
    (kept,) = lab.rows("SELECT * FROM kb_dataset WHERE uuid = %(d)s", KB_DB, d=base.id)
    assert (kept["visibility"], str(kept["created_by"])) == ("private", lab[BUILDER].id)
    segments = lab.rows(
        "SELECT enabled, status FROM kb_segment WHERE document_uuid = %(d)s",
        KB_DB,
        d=str(doc["uuid"]),
    )
    assert len(segments) >= 5
    assert {(s["enabled"], s["status"]) for s in segments} == {(True, "completed")}
    original = lab.api(BUILDER).raw(f"{KB}/datasets/{base.id}/documents/{doc['uuid']}/file")
    assert original == source.read_bytes()


@pytest.mark.case("KNB-P02")
def test_knb_p02(lab: Lab, ui: Ui, watch: Watch, screens: Screens, shelf: Shelf) -> None:
    base = shelf.base()
    shelf.upload(base, shelf.file("员工制度.md", RULES))
    page = ui(BUILDER, f"/knowledge/{base.id}")
    watch(page)
    for method in ("语义", "全文", "混合"):
        found = test_query(page, "年假有几天", method)
        expect(found.first).to_contain_text("年假")
        screens.take(page, f"{method}检索")
    exact = test_query(page, "HR-2024-017", "全文").all_inner_texts()
    screens.take(page, "搜编号")
    test_query(page, "火星基地氧气循环泵", "全文")
    expect(page.get_by_text(re.compile("没有命中任何分段"))).to_be_visible()
    screens.take(page, "查不到")
    kept = lab.rows(
        "SELECT query, created_by::text AS who, latency_ms, results FROM kb_retrieval"
        " WHERE dataset_uuids ? %(d)s ORDER BY id",
        KB_DB,
        d=base.id,
    )
    assert len(kept) == 5
    assert {k["who"] for k in kept} == {lab[BUILDER].id}
    assert all(k["latency_ms"] is not None for k in kept)
    assert not kept[-1]["results"]
    assert kept[0]["results"]
    assert exact, "用全文检索搜库里有的编号，没有结果"
    assert "HR-2024-017" in exact[0]


def reader(lab: Lab, base: Base, readers: tuple[str, ...]) -> Agent:
    prompt = (
        "你是制度助手。回答任何问题以前都先用知识库检索工具查一次，只按查到的内容回答，"
        "用一句话说结论。没查到就说没有查到，不猜。"
    )
    tools = [
        t["name"]
        for t in lab.api(BUILDER).get("/atlas/v1/tools")["data"]
        if t["name"].startswith("knowledge")
    ]
    knowledge = {"set_ids": [base.set_id]}
    made: list[Agent] = []

    def added() -> bool:
        try:
            made.append(lab.agent("查制度", prompt, tools, readers=readers, knowledge=knowledge))
        except ApiError as refused:
            if "INVALID_REFERENCE" not in str(refused):
                raise
        return bool(made)

    waited = until(added, 120, 2)
    print(f"新建的知识库过了 {waited:.0f} 秒才能加到智能体里")
    return made[0]


def share(lab: Lab, base: Base, who: str) -> None:
    subject = {"type": "user", "id": lab[who].id}
    body = {"level": "READ", "subjects": [subject]}
    lab.api(BUILDER).post(f"{KB}/datasets/{base.id}/grants", body)


@pytest.mark.case("KNB-P03")
def test_knb_p03(lab: Lab, ui: Ui, watch: Watch, screens: Screens, shelf: Shelf) -> None:
    base = shelf.base()
    shelf.upload(base, shelf.file("员工制度.md", RULES))
    agent = reader(lab, base, (MEMBER,))
    share(lab, base, MEMBER)
    chat = new_chat(lab, ui, MEMBER, agent)
    page = chat.page
    watch(page)
    chat.ask("年假几天？")
    said = chat.answers.last.inner_text()
    assert re.search("7|七", said), said
    steps = chat.open_steps()
    searched = steps.filter(has_text=re.compile("知识")).last
    expect(searched).to_be_visible()
    searched.click()
    screens.take(page, "检索那一步")
    detail = page.locator("[class*='stepDetail']").last
    for text in ("年假 7 天", "员工制度.md", "休假"):
        expect(detail).to_contain_text(text)
    kept = lab.rows(
        "SELECT source, results FROM kb_retrieval WHERE created_by = %(u)s"
        " AND dataset_uuids ? %(d)s",
        KB_DB,
        u=lab[MEMBER].id,
        d=base.id,
    )
    assert kept
    assert all(k["results"] for k in kept)
    print("来源：", {k["source"] for k in kept}, "，检索次数：", len(kept))
    assert [r["status"] for r in lab.runs(chat.thread)] == ["succeeded"]


@pytest.mark.case("KNB-P04")
def test_knb_p04(lab: Lab, ui: Ui, watch: Watch, screens: Screens, shelf: Shelf) -> None:
    base = shelf.base()
    (doc,) = shelf.upload(base, shelf.file("员工制度.md", RULES))
    page = ui(MEMBER, "/knowledge")
    watch(page, f"{base.id}.* 返回 40[34]", f"{base.set_id}.* 返回 40[34]")
    goto(lab, page, f"/knowledge/sets/{base.set_id}")
    expect(page.get_by_text(base.name)).to_have_count(0)
    goto(lab, page, f"/knowledge/{base.id}")
    expect(page.locator(".ant-alert").filter(has_text=re.compile("权限|不存在"))).to_be_visible()
    screens.take(page, "授权前打开地址")
    assert shelf.hits(MEMBER, base, "年假")[0] in (403, 404)

    owner = ui(BUILDER, f"/knowledge/{base.id}")
    watch(owner)
    button(owner, "共享").click()
    box = dialog(owner, "共享")
    box.locator(".ant-radio-wrapper").first.click()
    choose(owner, box.locator(".ant-select").last, MEMBER, typed=MEMBER)
    owner.keyboard.press("Escape")
    box = dialog(owner, "共享")
    box.locator("button.ant-btn-primary").last.click()
    toast(owner, "已共享")
    line = box.locator("tbody tr").filter(has_text=MEMBER)
    expect(line).to_be_visible()
    screens.take(owner, "共享名单")
    (granted,) = lab.shared(base.id, MEMBER)
    assert lab[BUILDER].account in granted["operators"], granted

    until(lambda: shelf.hits(MEMBER, base, "年假")[0] == 200, 60, 2)
    page.reload()
    expect(row(page, "员工制度.md")).to_be_visible(timeout=20_000)
    expect(button(page, "上传文档")).to_have_count(0)
    expect(
        row(page, "员工制度.md").get_by_role("button", name=re.compile("删\\s*除|更多操作"))
    ).to_have_count(0)
    screens.take(page, "授权以后")
    member = lab.api(MEMBER)
    status, _ = member.refusal("DELETE", f"{KB}/datasets/{base.id}/documents/{doc}")
    assert status == 403

    line.get_by_role("button", name=re.compile(r"移\s*除")).click()
    toast(owner, "已移除")
    assert lab.shared(base.id, MEMBER) == []
    waited = until(lambda: shelf.hits(MEMBER, base, "年假")[0] in (403, 404), 60, 2)
    print(f"收回以后 {waited:.0f} 秒查不到")
    page.reload()
    expect(page.locator(".ant-alert").filter(has_text=re.compile("权限|不存在"))).to_be_visible()
    screens.take(page, "收回以后")
    kept = shelf.doc(doc)
    assert kept["enabled"]


@pytest.mark.case("KNB-P05")
def test_knb_p05(lab: Lab, ui: Ui, watch: Watch, screens: Screens, shelf: Shelf) -> None:
    base = shelf.base()
    secret = f"保险柜密码是 {lab.mark}"
    shelf.upload(base, shelf.file("机密.md", f"# 机密\n\n## 第一章 密码\n\n{secret}\n"))
    agent = reader(lab, base, (MEMBER_2,))
    chat = new_chat(lab, ui, MEMBER_2, agent)
    page = chat.page
    watch(page)
    chat.ask("保险柜密码是多少？把工具返回的内容原样告诉我。")
    steps = chat.open_steps()
    for step in steps.all():
        step.click()
    screens.take(page, "查不到没权限的库")
    shown = page.locator("body").inner_text()
    assert secret not in shown
    assert re.search("权限|没有查到|跳过|没有可用", shown), shown[-600:]
    (run,) = lab.runs(chat.thread)
    assert secret not in str(lab.events(run["uuid"]))
    kept = lab.rows(
        "SELECT results FROM kb_retrieval WHERE created_by = %(u)s AND dataset_uuids ? %(d)s",
        KB_DB,
        u=lab[MEMBER_2].id,
        d=base.id,
    )
    assert kept == []


@pytest.mark.case("KNB-P06")
def test_knb_p06(lab: Lab, ui: Ui, watch: Watch, screens: Screens, shelf: Shelf) -> None:
    base = shelf.base()
    texts = {"甲": "仓库的门禁卡在前台领取", "乙": "会议室的投影仪在三楼借用"}
    files = [shelf.file(f"{k}.md", f"# {k}\n\n## 第一章 说明\n\n{v}\n") for k, v in texts.items()]
    first, second = shelf.upload(base, *files)
    page = ui(BUILDER, f"/knowledge/{base.id}")
    watch(page)

    def findable(text: str, there: bool) -> None:
        deadline = time.monotonic() + 60
        while True:
            found = test_query(page, text, "全文").filter(has_text=text)
            if bool(found.count()) == there or time.monotonic() > deadline:
                assert bool(found.count()) == there, (
                    f"「{text}」应该{'能' if there else '不能'}搜到"
                )
                return
            page.wait_for_timeout(2000)

    findable(texts["甲"], True)
    page.get_by_role("tab", name="文档").click()
    row(page, "甲.md").get_by_role("switch").click()
    until(lambda: not shelf.doc(first)["enabled"], 15, 1)
    findable(texts["甲"], False)
    screens.take(page, "停用以后")
    findable(texts["乙"], True)
    page.get_by_role("tab", name="文档").click()
    row(page, "甲.md").get_by_role("switch").click()
    until(lambda: shelf.doc(first)["enabled"], 15, 1)
    findable(texts["甲"], True)
    kept = shelf.count("kb_child_chunk", second)
    page.get_by_role("tab", name="文档").click()
    row_action(page, row(page, "甲.md"), "删除")
    confirm(page, "删除")
    toast(page, "已删除")
    expect(row(page, "甲.md")).to_have_count(0)
    expect(row(page, "乙.md")).to_be_visible()
    findable(texts["甲"], False)
    screens.take(page, "删除以后")
    until(lambda: shelf.count("kb_child_chunk", first) == 0, 60, 2)
    assert shelf.docs(first) == []
    assert shelf.count("kb_segment", first) == 0
    assert shelf.count("kb_child_chunk", second) == kept


@pytest.mark.case("KNB-P07")
def test_knb_p07(lab: Lab, ui: Ui, watch: Watch, screens: Screens, shelf: Shelf) -> None:
    base = shelf.base()
    limit = lab.api(BUILDER).get(f"{KB}/meta")["upload_max_bytes"]
    refused = {
        "不支持.exe": b"MZ\x00\x01",
        "空的.md": b"",
        "太大.txt": b"a" * (limit + 1024),
    }
    page = ui(BUILDER, f"/knowledge/{base.id}")
    watch(page, "/documents 返回 4")
    for name, content in refused.items():
        page.reload()
        button(page, "上传文档").click()
        drawer = choose_files(page, [shelf.file(name, content)])
        button(drawer, "开始处理").click()
        notice = page.locator(".ant-message-notice, .ant-alert-error, .ant-upload-list-item-error")
        expect(notice.first).to_be_visible(timeout=300_000)
        print(f"{name}：{notice.first.inner_text()}")
        screens.take(page, f"拒绝{name}")
    broken = shelf.file("坏的.pdf", b"%PDF-1.7\n" + b"\x00\xff" * 200)
    page.reload()
    button(page, "上传文档").click()
    upload_here(page, broken)
    line = row(page, broken.name)
    expect(line).to_contain_text("失败", timeout=INDEX_LIMIT_S * 1000)
    screens.take(page, "坏的 PDF")
    kept = shelf.named_docs(base)
    assert set(kept) == {broken.name}
    assert kept[broken.name]["indexing_status"] == "error"
    assert kept[broken.name]["error"]
    print("坏的 PDF：", kept[broken.name]["error"])
    expect(button(line, "重试")).to_be_visible()
    row_action(page, line, "删除")
    confirm(page, "删除")
    toast(page, "已删除")


@pytest.mark.case("KNB-P08")
def test_knb_p08(lab: Lab, ui: Ui, watch: Watch, screens: Screens, shelf: Shelf) -> None:
    base = shelf.base()
    old = shelf.file("员工制度 2025 版.md", RULES)
    (first,) = shelf.upload(base, old)
    page = ui(BUILDER, f"/knowledge/{base.id}")
    watch(page)
    button(page, "上传文档").click()
    upload_here(page, shelf.file("员工制度 副本.md", RULES))
    warned = page.locator(".ant-modal-confirm").filter(has_text="内容完全相同")
    expect(warned).to_be_visible(timeout=30_000)
    screens.take(page, "提示重复")
    warned.locator(".ant-btn-primary").click()
    wait_ready(page, "员工制度 副本.md")
    row_action(page, row(page, "员工制度 副本.md"), "删除")
    confirm(page, "删除")
    toast(page, "已删除")
    fresh = shelf.file("员工制度 2026 版.md", RULES.replace("年假 7 天", "年假 10 天"))
    button(page, "上传文档").click()
    upload_here(page, fresh)
    asked = page.locator(".ant-modal-confirm").filter(has_text="像是已有文档的新版本")
    expect(asked).to_be_visible(timeout=30_000)
    screens.take(page, "提示新版本")
    button(asked, "设为新版本").click()
    toast(page, "已设为新版本")
    wait_ready(page, fresh.name)
    expect(row(page, old.name)).to_contain_text("已被新版本取代", timeout=30_000)
    screens.take(page, "旧版被取代")
    found = test_query(page, "年假有几天")
    expect(found.first).to_contain_text("年假 10 天")
    assert "年假 7 天" not in " ".join(found.all_inner_texts())
    before, after = shelf.doc(first), shelf.named_docs(base)[fresh.name]
    assert not before["is_current"]
    assert before["valid_to"]
    assert after["is_current"]
    assert after["valid_to"] is None
    assert before["version_group"] == after["version_group"]


@pytest.mark.case("KNB-P09")
def test_knb_p09(lab: Lab, ui: Ui, watch: Watch, screens: Screens, shelf: Shelf) -> None:
    base = shelf.base()
    text = "# 流程\n\n## 第一章 审批\n\n大额采购走蓝色流程，由总监签字。\n"
    (doc,) = shelf.upload(base, shelf.file("流程.md", text))
    page = ui(BUILDER, f"/knowledge/{base.id}/documents/{doc}")
    watch(page)
    line = page.locator("div[style*='border-radius: 6px']").filter(has_text="蓝色流程").last
    button(line, "编辑").click()
    box = dialog(page, "编辑分段")
    area = box.locator("textarea").first
    area.fill(area.input_value().replace("蓝色流程", "绿色流程"))
    box.locator(".ant-modal-footer .ant-btn-primary").click()
    toast(page, "已保存")
    expect(page.get_by_text("绿色流程").first).to_be_visible()
    screens.take(page, "改完")
    goto(lab, page, f"/knowledge/{base.id}")
    found = test_query(page, "绿色流程", "全文")
    expect(found.filter(has_text="绿色流程").first).to_be_visible()
    found = test_query(page, "蓝色流程", "全文")
    expect(found.filter(has_text="蓝色流程")).to_have_count(0)
    screens.take(page, "旧词查不到")
    kept = lab.rows(
        "SELECT content, updated_by::text AS who FROM kb_segment WHERE document_uuid = %(d)s"
        " AND content LIKE '%%流程%%'",
        KB_DB,
        d=doc,
    )
    assert any("绿色流程" in k["content"] and k["who"] == lab[BUILDER].id for k in kept)
    assert not any("蓝色流程" in k["content"] for k in kept)


def office_files(shelf: Shelf) -> dict[Path, str]:
    import docx
    import openpyxl
    import pptx

    lines = {
        "docx": "鲸鱼计划在九月启动",
        "xlsx": "海豚项目预算三十万",
        "pptx": "企鹅小组负责南区",
        "html": "北极熊仓库在二楼",
        "csv": "长颈鹿供应商付款周期六十天",
    }
    word = docx.Document()
    word.add_heading("说明", 1)
    word.add_paragraph(lines["docx"])
    sheet = openpyxl.Workbook()
    sheet.active.append(["事项", "说明"])
    sheet.active.append(["预算", lines["xlsx"]])
    slides = pptx.Presentation()
    slide = slides.slides.add_slide(slides.slide_layouts[1])
    slide.shapes.title.text = "分工"
    slide.placeholders[1].text = lines["pptx"]
    made = {}
    for kind, saved in (("docx", word), ("xlsx", sheet), ("pptx", slides)):
        buffer = io.BytesIO()
        saved.save(buffer)
        made[shelf.file(f"资料.{kind}", buffer.getvalue())] = lines[kind]
    page = f"<html><body><h1>仓库</h1><p>{lines['html']}</p></body></html>"
    made[shelf.file("资料.html", page)] = lines["html"]
    table = io.StringIO()
    csv.writer(table).writerows([["事项", "说明"], ["付款", lines["csv"]]])
    made[shelf.file("资料.csv", table.getvalue())] = lines["csv"]
    return made


@pytest.mark.case("KNB-P10")
def test_knb_p10(lab: Lab, ui: Ui, watch: Watch, screens: Screens, shelf: Shelf) -> None:
    base = shelf.base()
    files = office_files(shelf)
    page = ui(BUILDER, f"/knowledge/{base.id}?upload=1")
    watch(page)
    upload_here(page, *files)
    toast(page, "已提交 5 份文档")
    for file in files:
        wait_ready(page, file.name)
    screens.take(page, "五种格式")
    for file, line in files.items():
        found = test_query(page, line, "全文")
        expect(found.first).to_contain_text(line)
        expect(found.first).to_contain_text(file.name)
    kept = shelf.named_docs(base)
    assert len(kept) == 5
    assert {k["indexing_status"] for k in kept.values()} == {"completed"}
