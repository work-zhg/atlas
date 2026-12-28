from __future__ import annotations

from collections.abc import Callable

import pytest
from atlas_itest.browser import PageProblems, Screens, button, dialog, field, row, toast
from atlas_itest.walk import quiet
from conftest import BASIC, OPS, UI, Desk
from playwright.sync_api import Page, expect

Console = Callable[..., Page]
Watch = Callable[..., PageProblems]
SETUP = f"{OPS}/systems/atlas/proxy/tenant-setup"
GENERAL = "通用助手"
ABOUT = "SELECT description FROM agent WHERE tenant_uuid = %(t)s AND name = %(n)s"


@pytest.mark.case("TPL-P01")
def test_tpl_p01(desk: Desk, console: Console, watch: Watch, screens: Screens) -> None:
    general = desk.api.get(f"{SETUP}/general-agent")
    skills = desk.api.get(f"{SETUP}/skills")["skills"]
    dropped = next(s for s in skills if s not in general["template"]["skills"])
    older = desk.open("改模板之前", *BASIC, first_login=False)
    words, question = f"照改过的模板建的 {desk.mark}", f"问一个 {desk.mark}"
    page = console(f"{UI}/template")
    watch(page)
    quiet(page)
    screens.take(page, "原来的模板")
    try:
        row(page, "默认智能体").get_by_text("编辑", exact=True).click()
        box = dialog(page, "默认智能体")
        field(box, "描述").fill(words)
        asks = box.locator(".ant-form-item").filter(has_text="推荐问题").locator("input").last
        asks.fill(question)
        asks.press("Enter")
        screens.take(page, "改默认智能体")
        button(box, "保存").click()
        toast(page, "对新开通的企业生效")
        row(page, "默认技能").get_by_text("编辑", exact=True).click()
        box = dialog(page, "默认技能")
        chosen = box.locator(".ant-select-selection-item").filter(
            has=page.get_by_text(dropped, exact=True)
        )
        chosen.first.locator(".ant-select-selection-item-remove").click()
        button(box, "保存").click()
        toast(page, "对新开通的企业生效")
        tags = row(page, "默认技能").locator(".ant-tag")
        expect(tags.get_by_text(dropped, exact=True)).to_have_count(0)
        screens.take(page, "改完的模板")
        newer = desk.open("照着模板建", *BASIC)
    finally:
        desk.api.put(f"{SETUP}/skills", {"skills": skills})
        kept = general["template"] if general["customized"] else None
        desk.api.put(f"{SETUP}/general-agent", {"template": kept})
    boss = desk.boss(newer)
    (made,) = [a for a in boss.get("/atlas/v1/agents")["data"] if a["name"] == GENERAL]
    spec = str(boss.get(f"/atlas/v1/agents/{made['id']}"))
    assert question in spec
    installed = {s["slug"] for s in boss.get("/atlas/v1/skills")["data"]}
    print("新企业的技能：", installed, "；去掉的是", dropped)
    assert dropped not in installed
    assert set(skills) - {dropped} <= installed
    assert desk.rows("atlas", ABOUT, t=newer.id, n=GENERAL) == [{"description": words}]
    before = desk.rows("atlas", ABOUT, t=older.id, n=GENERAL)
    assert before == [{"description": general["template"]["description"]}]
    page.reload()
    quiet(page)
    assert row(page, "默认技能").locator(".ant-tag").all_inner_texts() == skills
    assert desk.api.get(f"{SETUP}/general-agent") == general
    screens.take(page, "改回去了")
