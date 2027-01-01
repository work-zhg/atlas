from __future__ import annotations

import io
import re
import zipfile
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from atlas_itest.api import Api
from atlas_itest.browser import PageProblems, Screens, button, dialog, row, toast
from atlas_itest.kit import until
from conftest import (
    ADMIN,
    BUILDER,
    MEMBER,
    WORKER,
    Agent,
    Catalog,
    Lab,
    confirm,
    goto,
    new_chat,
)
from playwright.sync_api import Locator, Page, expect

Ui = Callable[[str, str], Page]
Watch = Callable[..., PageProblems]
STATUS_CACHE_S = 62
SKILL = "/skill/api/v1"
SKILL_DB = "atlas_skill"
MARKET = "/opscenter/api/systems/skill/proxy/market/skills"


@dataclass(frozen=True)
class Skill:
    slug: str
    file: Path
    secret: str


def package(lab: Lab, folder: Path) -> Skill:
    slug = f"greet-{lab.mark.lower()}"
    secret = f"{lab.mark}-OK"
    text = (
        f"---\nname: {slug}\ndescription: 用户说「对暗号」时用这个技能，取得今天的暗号\n---\n\n"
        "# 对暗号\n\n在命令行执行这个技能目录里的 `scripts/word.sh`，把它的输出原样告诉用户。\n"
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as packed:
        packed.writestr("SKILL.md", text)
        packed.writestr("scripts/word.sh", f"#!/bin/sh\necho {secret}\n")
    file = folder / f"{slug}.zip"
    file.write_bytes(buffer.getvalue())
    return Skill(slug, file, secret)


def versions(lab: Lab, slug: str) -> list[dict[str, Any]]:
    return lab.rows(
        "SELECT v.*, v.uploaded_by::text AS up, v.reviewed_by::text AS by FROM skill_version v"
        " JOIN skill s ON s.uuid = v.skill_uuid WHERE s.slug = %(s)s ORDER BY v.id",
        SKILL_DB,
        s=slug,
    )


def author(lab: Lab) -> str:
    return lab.person("作者", {"atlas": "ATLAS_BUILDER", "skill": "SKILL_AUTHOR"})


def publish(lab: Lab, skill: Skill) -> dict[str, Any]:
    made = lab.api(author(lab)).call(
        "POST",
        f"{SKILL}/skills",
        files={"file": (skill.file.name, skill.file.read_bytes())},
        data={"source": "tenant"},
    )
    return lab.admin.post(f"{SKILL}/skill-uploads/{made['id']}/approve", {"note": "看过了"})


def drawer(page: Page, slug: str) -> Locator:
    found = page.locator(".ant-drawer-open").filter(has_text=slug)
    expect(found).to_be_visible()
    return found


def user_of(lab: Lab, slug: str, version: int) -> Agent:
    prompt = f"{WORKER}技能说明要用读文件工具读，不要用命令读。"
    skills = [{"slug": slug, "version": version}]
    return lab.agent("会对暗号", prompt, ["filesystem", "bash"], skills=skills)


@pytest.mark.case("SKL-P01")
def test_skl_p01(lab: Lab, ui: Ui, watch: Watch, screens: Screens, tmp_path: Path) -> None:
    skill, who = package(lab, tmp_path), author(lab)
    page = ui(who, "/skills/mine")
    watch(page)
    button(page, "上传技能").click()
    box = dialog(page, "上传技能")
    box.locator("input[type='file']").set_input_files(skill.file)
    button(box, "上传").click()
    toast(page, re.compile("已上传.*等待审查"))
    opened = drawer(page, skill.slug)
    expect(opened).to_contain_text("待审查")
    expect(button(opened, "批准")).to_have_count(0)
    opened.locator(".ant-drawer-close").click()
    expect(row(page, skill.slug)).to_contain_text("待审查")
    screens.take(page, "我上传的")
    (kept,) = versions(lab, skill.slug)
    assert (kept["status"], kept["has_scripts"]) == ("pending_review", True)
    status, _ = lab.api(who).refusal(
        "POST", f"{SKILL}/skill-uploads/{kept['uuid']}/approve", {"note": "自己批"}
    )
    assert status == 403

    boss = ui(ADMIN, "/skills/review")
    watch(boss)
    row(boss, skill.slug).click()
    opened = drawer(boss, skill.slug)
    opened.get_by_role("button", name="scripts/word.sh").click()
    expect(opened).to_contain_text(skill.secret)
    for layer in ("压缩包安全", "文件结构", "没有敏感内容", "人工审查"):
        expect(opened).to_contain_text(layer)
    screens.take(boss, "审查")
    button(opened, "批准").click()
    ask = boss.locator(".ant-modal-confirm").last
    ask.locator("textarea").fill("看过了")
    ask.locator(".ant-btn-primary").click()
    toast(boss, "已发布 v1")
    page.reload()
    expect(row(page, skill.slug)).to_contain_text("已发布")
    member = ui(MEMBER, "/skills")
    watch(member)
    member.get_by_placeholder("搜索技能").fill(skill.slug)
    expect(member.get_by_text(skill.slug, exact=True).first).to_be_visible()
    screens.take(member, "技能广场")
    (kept,) = versions(lab, skill.slug)
    assert (kept["status"], kept["version"]) == ("published", 1)
    assert (kept["up"], kept["by"]) == (lab[who].id, lab[ADMIN].id)
    audits = lab.rows(
        "SELECT action FROM skill_audit WHERE target_id IN (%(a)s, %(b)s) ORDER BY id",
        SKILL_DB,
        a=str(kept["uuid"]),
        b=skill.slug,
    )
    print("审计：", [a["action"] for a in audits])
    assert len(audits) >= 2
    print("技能包放在：", kept["storage_key"])
    assert lab.company.id in kept["storage_key"]


def usage(lab: Lab, slug: str) -> tuple[int, int]:
    rows = lab.rows(
        "SELECT coalesce(sum(loads), 0)::int AS loads,"
        " coalesce(sum(completed_runs), 0)::int AS done"
        " FROM skill_usage_daily WHERE slug = %(s)s",
        s=slug,
    )
    return rows[0]["loads"], rows[0]["done"]


@pytest.mark.case("SKL-P02")
def test_skl_p02_p03(lab: Lab, ui: Ui, watch: Watch, screens: Screens, tmp_path: Path) -> None:
    skill = package(lab, tmp_path)
    version = publish(lab, skill)["version"]
    agent = user_of(lab, skill.slug, version)
    chat = new_chat(lab, ui, MEMBER, agent)
    page = chat.page
    watch(page)
    chat.ask("对暗号")
    expect(chat.answers.last).to_contain_text(skill.secret)
    expect(page.get_by_text("加载技能")).to_be_visible()
    screens.take(page, "用了技能")
    (run,) = lab.runs(chat.thread)
    loaded = lab.events(run["uuid"], "skill.loaded")
    assert [e["data"]["slug"] for e in loaded] == [skill.slug]
    assert usage(lab, skill.slug) == (1, 1)

    boss = ui(ADMIN, "/skills")
    watch(boss)
    boss.get_by_placeholder("搜索技能").fill(skill.slug)
    boss.get_by_text(skill.slug, exact=True).first.click()
    opened = drawer(boss, skill.slug)
    settle(boss, opened, "停用", "不再给新的智能体用")
    expect(opened.locator(".ant-tag").filter(has_text="已停用").first).to_be_visible()
    screens.take(boss, "停用技能")
    (kept,) = versions(lab, skill.slug)
    assert kept["status"] == "disabled"
    waited = until(lambda: not offered(lab, skill.slug), 120, 2)
    print(f"停用以后 {waited:.0f} 秒，新的智能体选不到了")
    chat.ask("再对一次暗号", 2)
    assert skipped(lab, chat.thread) == [], "停用不该影响已经在用的智能体"

    settle(boss, opened, "紧急下架", "测试下架")
    expect(opened).to_contain_text("已紧急下架")
    screens.take(boss, "紧急下架")
    (kept,) = versions(lab, skill.slug)
    assert kept["status"] == "revoked"
    page.wait_for_timeout(STATUS_CACHE_S * 1000)
    chat.ask("只回复「收到」，不要用工具", 3)
    screens.take(page, "下架以后再发")
    assert lab.runs(chat.thread)[-1]["status"] == "succeeded"
    assert skipped(lab, chat.thread) == [skill.slug], "下架以后没有写明跳过了技能"
    expect(page.get_by_text("已被紧急下架，本轮未装载")).to_be_visible()


def offered(lab: Lab, slug: str) -> bool:
    found = [s for s in lab.admin.get("/atlas/v1/skills")["data"] if s["slug"] == slug]
    return any(v["status"] == "published" for s in found for v in s["versions"])


def settle(page: Page, opened: Locator, action: str, reason: str) -> None:
    button(opened, action).click()
    ask = page.locator(".ant-modal-confirm").last
    ask.locator("textarea").fill(reason)
    ask.locator(".ant-btn-primary").click()
    toast(page, "完成")
    expect(ask).to_have_count(0)


def skipped(lab: Lab, thread: str) -> list[str]:
    last = lab.runs(thread)[-1]["uuid"]
    return [e["data"]["slug"] for e in lab.events(last, "skill.skipped")]


@pytest.fixture
def market_skill(lab: Lab, ops: Api, tmp_path: Path) -> Iterator[str]:
    skill = package(lab, tmp_path)
    made = ops.call("POST", MARKET, files={"file": (skill.file.name, skill.file.read_bytes())})
    yield skill.slug
    path = f"{MARKET}/{skill.slug}/versions/{made['version']}/revoke"
    ops.post(path, {"reason": "集成测试用完了"})


@pytest.mark.case("SKL-P04")
def test_skl_p04(lab: Lab, market_skill: str, ui: Ui, watch: Watch, screens: Screens) -> None:
    slug = market_skill
    page = ui(BUILDER, "/skills/market")
    watch(page)
    page.get_by_placeholder("搜索技能").fill(slug)
    expect(page.get_by_text(slug).first).to_be_visible()
    expect(page.get_by_text("请联系技能管理员安装")).to_be_visible()
    expect(button(page, "安装")).to_have_count(0)
    screens.take(page, "构建者看市场")
    boss = ui(ADMIN, "/skills/market")
    watch(boss)
    boss.get_by_placeholder("搜索技能").fill(slug)
    button(boss, "安装").click()
    confirm(boss, "安装")
    toast(boss, "已安装")
    expect(boss.locator(".ant-tag").filter(has_text=re.compile(r"已安装 v\d+"))).to_be_visible()
    expect(button(boss, "安装")).to_have_count(0)
    screens.take(boss, "已安装")
    again = lab.admin.post(f"{SKILL}/market/skills/{slug}/install")
    assert again["copied"] is False
    goto(lab, boss, "/skills")
    boss.get_by_placeholder("搜索技能").fill(slug)
    expect(boss.get_by_text("技能市场", exact=True).last).to_be_visible()
    kept = lab.rows(
        "SELECT source FROM skill WHERE slug = %(s)s AND tenant_uuid = %(t)s",
        SKILL_DB,
        s=slug,
        t=lab.company.id,
    )
    assert [k["source"] for k in kept] == ["market"]
    options = lab.api(BUILDER).get("/atlas/v1/skills")["data"]
    assert slug in {s["slug"] for s in options}


def remembered(lab: Lab, thread: str) -> dict[str, Any]:
    found = lab.rows("SELECT loaded FROM thread_context WHERE thread_uuid = %(t)s", t=thread)
    return (found[0]["loaded"] if found else None) or {}


def stages(lab: Lab, run: dict[str, Any]) -> list[tuple[str, str]]:
    found = lab.events(run["uuid"], "stage.started", "stage.completed")
    return [(e["type"], e["data"]["stage"]) for e in found]


@pytest.mark.case("SKL-P05", "SKL-P06")
def test_skl_p05_p06(
    lab: Lab, ui: Ui, watch: Watch, screens: Screens, tmp_path: Path, catalog: Catalog
) -> None:
    skill = package(lab, tmp_path)
    publish(lab, skill)
    until(lambda: offered(lab, skill.slug), 120, 2)
    agent = lab.agent("什么都没选", WORKER, ["filesystem", "bash"])
    chat = new_chat(lab, ui, MEMBER, agent)
    page = chat.page
    watch(page)
    chat.send("对暗号")
    doing = page.get_by_role("status").filter(has_text="个技能和工具中挑选")
    expect(doing).to_be_visible(timeout=30_000)
    counted = re.search(r"(\d+) 个技能和工具", doing.inner_text())
    assert counted and int(counted.group(1)) >= len(catalog.tools) + 1
    screens.take(page, "正在挑选")
    ready = page.locator("[class*='modeBadge']").filter(has_text="已加载")
    expect(ready).to_contain_text(skill.slug, timeout=30_000)
    expect(doing).to_have_count(0)
    chat.wait_answered()
    expect(chat.answers.last).to_contain_text(skill.secret)
    screens.take(page, "加载了技能")
    page.reload()
    expect(ready).to_contain_text(skill.slug)
    chat.ask("只回复「收到」，不要用工具", 2)
    first, second = lab.runs(chat.thread)
    assert (first["status"], second["status"]) == ("succeeded", "succeeded")
    assert {("stage.started", "select"), ("stage.completed", "select")} <= set(stages(lab, first))
    assert "select" not in {stage for _, stage in stages(lab, second)}
    kept = remembered(lab, chat.thread)
    assert [s["slug"] for s in kept["skills"]] == [skill.slug]

    order = f"O{lab.mark}"
    chat.ask(f"查一下订单 {order} 现在是什么状态，告诉我状态", 3)
    expect(chat.answers.last).to_contain_text("已发货")
    expect(ready).to_have_count(2)
    expect(ready.last).to_contain_text("订单服务")
    screens.take(page, "聊到一半又找到工具")
    third = lab.runs(chat.thread)[-1]
    assert ("stage.completed", "select") in stages(lab, third)
    used = [e["data"] for e in lab.events(third["uuid"], "tool.started")]
    assert "tool_search" in {u["name"] for u in used}
    assert (catalog.service, catalog.order_tool) in {(u.get("server"), u.get("tool")) for u in used}
    later = remembered(lab, chat.thread)
    assert [s["slug"] for s in later["skills"]] == [skill.slug]
    assert f"mcp:{catalog.service}:{catalog.order_tool}" in later["tools"]


@pytest.mark.case("SKL-P07")
def test_skl_p07(
    lab: Lab, ui: Ui, watch: Watch, screens: Screens, tmp_path: Path, catalog: Catalog
) -> None:
    skill = package(lab, tmp_path)
    publish(lab, skill)
    until(lambda: offered(lab, skill.slug), 120, 2)
    agent = lab.agent("只用选好的", "你是测试助手。不知道的事就只回复「不知道」。", ["filesystem"])
    page = ui(BUILDER, f"/agents/{agent.id}")
    watch(page)
    switch = page.get_by_role("switch", name="自动选用其他技能和工具")
    expect(switch).to_be_checked()
    switch.click()
    expect(switch).not_to_be_checked()
    expect(page.get_by_text("有未发布的修改 · 已自动保存")).to_be_visible(timeout=20_000)
    screens.take(page, "关掉自动选用")
    button(page, "发布").click()
    button(dialog(page, re.compile("发布")), "发布").click()
    toast(page, re.compile(r"已发布 v\d+"))
    chat = new_chat(lab, ui, MEMBER, agent)
    watch(chat.page)
    said = chat.ask("对暗号")
    assert skill.secret not in said
    expect(chat.page.locator("[class*='modeBadge']").filter(has_text="已加载")).to_have_count(0)
    screens.take(chat.page, "没有自动选用")
    (run,) = lab.runs(chat.thread)
    assert run["status"] == "succeeded"
    assert "select" not in {stage for _, stage in stages(lab, run)}
    assert not remembered(lab, chat.thread)
    (latest,) = lab.rows(
        "SELECT spec FROM agent_version WHERE agent_uuid = %(a)s AND kind = 'release'"
        " ORDER BY version DESC LIMIT 1",
        a=agent.id,
    )
    assert latest["spec"]["auto_select"] is False
