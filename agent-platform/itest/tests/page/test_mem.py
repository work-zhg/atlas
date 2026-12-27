from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

import pytest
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
from conftest import ATLAS, Agent, Lab, confirm, goto, new_chat
from playwright.sync_api import Page, expect

Ui = Callable[[str, str], Page]
Watch = Callable[..., PageProblems]
TASTE = "喜欢简短的回答"
KEEPER = (
    "你是测试助手，能用记忆工具。用户说要记住什么，就立刻用记忆工具存一条，内容照抄用户的原话；"
    "用户说忘掉哪条，就用记忆工具删掉那一条。做完只回复用户指定的话。其他时候直接回答，不用工具。"
)


def someone(lab: Lab) -> str:
    return lab.person("记忆", {"atlas": "ATLAS_MEMBER"})


def keeper(lab: Lab, who: str) -> Agent:
    return lab.agent("有记忆", KEEPER, ["memory"], readers=(who,))


def entries(lab: Lab, who: str, status: str = "active") -> list[dict[str, Any]]:
    return lab.api(who).get(f"{ATLAS}/memories/entries", status=status, limit=50)["data"]


def add(lab: Lab, who: str, content: str) -> dict[str, Any]:
    body = {
        "topic": "偏好-测试",
        "content": content,
        "topic_description": "测试用的偏好",
        "resident": True,
    }
    return lab.api(who).post(f"{ATLAS}/memories/entries", body)


@pytest.mark.case("MEM-P01")
def test_mem_p01(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    who = someone(lab)
    agent = keeper(lab, who)
    chat = new_chat(lab, ui, who, agent)
    page = chat.page
    watch(page)
    chat.ask(f"记住：我{TASTE}。做完告诉我「记住了」")
    expect(chat.answers.last).to_contain_text("记住了")
    expect(chat.open_steps().filter(has_text="记").first).to_be_visible()
    screens.take(page, "记住了")
    first = chat.thread
    (kept,) = [e for e in entries(lab, who) if "简短" in e["content"]]
    assert (kept["source"], kept["origin"]["thread"]) == ("agent", first)
    goto(lab, page, "/memories")
    line = row(page, "简短")
    expect(line).to_be_visible()
    expect(line.locator(f"a[href*='{first}']")).to_be_visible()
    screens.take(page, "记忆页面")
    fresh = new_chat(lab, ui, who, agent)
    said = fresh.ask("不要用工具。你知道我喜欢什么样的回答吗？用一句话说")
    screens.take(fresh.page, "新会话")
    assert re.search("简短|简洁", said), said
    writes = lab.api(who).get(f"{ATLAS}/memories/revisions", limit=50)["data"]
    assert [w["kind"] for w in writes if kept["number"] in w["added"]] == ["write"]


@pytest.mark.case("MEM-P02")
def test_mem_p02(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    who = someone(lab)
    agent = keeper(lab, who)
    number = add(lab, who, f"我{TASTE}，尤其是周报")["number"]
    chat = new_chat(lab, ui, who, agent)
    page = chat.page
    watch(page)
    chat.ask("忘掉「喜欢简短的回答」那一条记忆。做完只回复「忘了」")
    expect(chat.answers.last).to_contain_text("忘了")
    screens.take(page, "忘了")
    assert [e for e in entries(lab, who) if e["number"] == number] == []
    gone = [e for e in entries(lab, who, "deleted") if e["number"] == number]
    assert len(gone) == 1
    goto(lab, page, "/memories")
    expect(page.get_by_text("还没有").or_(page.get_by_text("条目")).first).to_be_visible()
    expect(row(page, "尤其是周报")).to_have_count(0)
    page.get_by_text("已删除", exact=True).click()
    expect(row(page, "尤其是周报")).to_be_visible()
    screens.take(page, "已删除")
    fresh = new_chat(lab, ui, who, agent)
    said = fresh.ask("不要用工具。你记得我对周报有什么偏好吗？不知道就只回复「不知道」")
    assert "简短" not in said, said


@pytest.mark.case("MEM-P03")
def test_mem_p03(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    who = someone(lab)
    page = ui(who, "/memories")
    watch(page)
    button(page, "添加").click()
    box = dialog(page, "添加记忆")
    box.locator("textarea").fill("周报每周五下午交")
    if not box.get_by_label("主题编码").count():
        choose(page, box.locator(".ant-select").first, "新建主题")
    field(box, "主题编码").fill("工作-周报")
    field(box, "收什么、不收什么").fill("写周报的习惯")
    button(box, "保存").click()
    toast(page, re.compile(r"已记住 #\d+"))
    line = row(page, "周报每周五下午交")
    expect(line).to_be_visible()
    (old,) = entries(lab, who)

    button(line, "更正").click()
    box = dialog(page, "更正")
    box.locator("textarea").fill("周报每周四下午交")
    button(box, "保存").click()
    toast(page, "已更正")
    line = row(page, "周报每周四下午交")
    expect(line).to_be_visible()
    expect(row(page, "周报每周五下午交")).to_have_count(0)
    row_action(page, line, "演变过程")
    drawer = page.locator(".ant-drawer-open")
    expect(drawer).to_contain_text("周报每周五下午交")
    expect(drawer).to_contain_text("周报每周四下午交")
    screens.take(page, "演变过程")
    drawer.locator(".ant-drawer-close").click()
    (new,) = entries(lab, who)
    (before,) = [e for e in entries(lab, who, "deleted") if e["number"] == old["number"]]
    assert before["superseded_by"] == new["number"]

    page.get_by_role("tab", name="修订历史").click()
    button(page.locator("tbody tr.ant-table-row:visible").first, "撤销").click()
    confirm(page, "撤销")
    toast(page, "已撤销")
    expect(page.get_by_text("已撤销", exact=True).first).to_be_visible()
    screens.take(page, "撤销以后")
    page.get_by_role("tab", name="条目").click()
    expect(row(page, "周报每周五下午交")).to_be_visible()
    expect(row(page, "周报每周四下午交")).to_have_count(0)

    page.get_by_text("已删除", exact=True).click()
    button(row(page, "周报每周四下午交"), "恢复").click()
    toast(page, "已恢复")
    page.get_by_text("有效", exact=True).click()
    line = row(page, "周报每周四下午交")
    expect(line).to_be_visible()
    row_action(page, line, "彻底删除")
    confirm(page, "彻底删除")
    toast(page, "已彻底删除")
    page.get_by_text("全部", exact=True).last.click()
    expect(row(page, "周报每周四下午交")).to_have_count(0)
    screens.take(page, "彻底删除以后")
    assert [e for e in entries(lab, who, "all") if e["number"] == new["number"]] == []


@pytest.mark.case("MEM-P04")
def test_mem_p04(lab: Lab, ui: Ui, watch: Watch, screens: Screens) -> None:
    who = someone(lab)
    agent = keeper(lab, who)
    add(lab, who, "我的工号是 7421")
    page = ui(who, "/memories")
    watch(page)
    page.get_by_role("switch").first.click()
    toast(page, "已暂停：不会再记住新内容")
    expect(page.locator(".ant-alert").filter(has_text="已有的记忆照常使用")).to_be_visible()
    screens.take(page, "暂停")
    (setting,) = lab.rows(
        "SELECT paused FROM memory_user_setting WHERE user_uuid = %(u)s", u=lab[who].id
    )
    assert setting["paused"] is True

    def tell(text: str) -> str:
        goto(lab, page, f"/?agent={agent.id}")
        chat = new_chat(lab, ui, who, agent)
        said = chat.ask(text)
        chat.page.close()
        return said

    said = tell("记住：我养了一只猫。然后告诉我：我的工号是多少？")
    assert "7421" in said, said
    assert len(entries(lab, who)) == 1
    goto(lab, page, "/memories")
    page.get_by_role("switch").first.click()
    toast(page, "已恢复记住新内容")
    tell("记住：我养了一只猫。做完只回复「收到」")
    until(lambda: any("猫" in e["content"] for e in entries(lab, who)), 30, 2)
