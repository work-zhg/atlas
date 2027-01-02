from __future__ import annotations

import os
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from atlas_itest.browser import PageProblems, Screens, button, pick
from atlas_itest.config import Config
from atlas_itest.kit import settle, until
from atlas_itest.walk import quiet
from conftest import (
    EVERYONE,
    MINE,
    PROXY,
    REPORT,
    SOON_S,
    TENANTS,
    USAGE,
    Pipe,
    asked,
    drawer,
    let_see_views,
    panel,
    shut,
    talk,
    today,
    yesterday,
)
from playwright.sync_api import Page, expect

Ui = Callable[..., Page]
Watch = Callable[..., PageProblems]
ADMIN, MEMBER, ANALYST = "甲管理员", "甲成员一", "甲报表管理员"
PEOPLE = {MEMBER: {"atlas": "ATLAS_MEMBER"}, ANALYST: {"report": "REPORT_ADMIN"}}
LIVE, STOPPED = "当天更新", "当天的数据停在"
TOPIC = "模型用量与费用"
BEHIND_S = 1200


def lately(moment: str) -> timedelta:
    return datetime.now(UTC) - datetime.fromisoformat(moment)


@pytest.mark.case("LIV-P01")
def test_liv_p01(
    config: Config,
    api_as: Callable[..., Any],
    page_as: Callable[..., Page],
    ui: Ui,
    pipe: Pipe,
    watch: Watch,
    screens: Screens,
) -> None:
    label = os.environ.get("ITEST_COMPANY", "jia")
    company = settle(config, label, PEOPLE, ADMIN)
    let_see_views(api_as(company, ADMIN), company.people[ANALYST].id)
    boss = api_as(company, ANALYST)
    before = pipe.counted(today()).get(company.id, (0,))[0]
    answered = talk(api_as(company, MEMBER))
    until(lambda: pipe.counted(today()).get(company.id, (0,))[0] > before, 60, 2)

    def caught_up() -> bool:
        (line,) = asked(boss, f"SELECT SUM(call_count) AS n FROM {MINE} WHERE biz_date = CURDATE()")
        shown, real = round(float(line["n"] or 0)), pipe.counted(today())[company.id][0]
        print(f"{lately(answered.isoformat()).seconds} 秒：报表平台 {shown}，模型平台 {real}")
        return shown == real

    took = until(caught_up, SOON_S, 20)
    print(f"回答完以后 {took:.0f} 秒看到")
    view = boss.get(f"{REPORT}/views/{MINE}")
    print("数据截至", view["data_until"])
    assert datetime.fromisoformat(view["data_until"]) >= answered - timedelta(minutes=1)
    assert view["late"] is False
    page = page_as(company, ANALYST, "/report-ui/views")
    watch(page)
    quiet(page)
    line = page.locator("tbody tr.ant-table-row").filter(has_text=MINE)
    expect(line).to_contain_text(f"{today()}")
    screens.take(page, "数据视图写着截至今天几点")
    line.click()
    expect(page.locator("tbody tr.ant-table-row").first).to_contain_text(f"{today()}")
    screens.take(page, "预览今天的数据")
    ops = ui()
    expect(ops.get_by_text(STOPPED)).to_have_count(0)
    screens.take(ops, "数据任务没有提醒")
    (kept,) = pipe.rows(
        "SELECT r.settled FROM dp_release r JOIN dp_table t ON t.table_uuid = r.table_uuid"
        " WHERE t.code = %(c)s AND r.biz_date = %(d)s",
        c=MINE,
        d=today(),
    )
    assert kept["settled"] is False


@pytest.mark.case("LIV-P02")
def test_liv_p02(ui: Ui, pipe: Pipe, watch: Watch, screens: Screens) -> None:
    page = ui()
    watch(page)
    lines = page.locator("main tbody tr.ant-table-row")
    expect(lines.first).to_be_visible()
    assert not [t for t in lines.all_inner_texts() if LIVE in t]
    pick(page, "类型", LIVE)
    quiet(page)
    expect(lines.first).to_contain_text(LIVE)
    shown = lines.all_inner_texts()
    screens.take(page, "只看当天更新")
    assert all(LIVE in t for t in shown)
    batches = pipe.batches("live")
    newest = batches[0]
    print("最近一批：", newest["biz_date"], newest["status"], newest["opened_at"])
    assert newest["biz_date"] == f"{today()}"
    assert lately(newest["opened_at"]) < timedelta(minutes=10)
    done = next(b for b in batches if b["status"] == "done" and b["biz_date"] == f"{today()}")
    page = ui(f"?batch={done['batch_uuid']}")
    watch(page)
    box = drawer(page)
    rows = box.locator("tbody tr.ant-table-row")
    expect(rows).to_have_count(done["total"])
    assert not box.get_by_role("button", name="重新执行").count()
    runs = pipe.runs(done["batch_uuid"])
    assert USAGE in runs and TENANTS in runs
    still = []
    for title, run in runs.items():
        last = pipe.run(run["run_uuid"])["attempts"][-1]
        if last["rows_read"] and last["rows_written"] == 0:
            still.append(title)
    print("没有变化的：", still)
    assert still, "这一批每张表都变了，换一批再看"
    line = rows.filter(has_text=still[0]).first
    line.locator(".ant-table-row-expand-icon").click()
    inside = box.locator(".ant-table-expanded-row").first
    expect(inside).to_contain_text("数据没有变化，沿用上一次的结果")
    screens.take(page, "没有变化的表")
    shut(page)
    button(page, "数据表").click()
    box = drawer(page)
    for title, who in ((USAGE, "企业可用"), (TENANTS, "平台可用")):
        one = box.locator("tbody tr.ant-table-row").filter(has_text=title).first
        expect(one).to_contain_text(who)
        expect(one).to_contain_text("几分钟")
    screens.take(page, "数据表")
    codes = {t["code"]: t["view"] for t in pipe.ops.get(f"{PROXY}/tables")["data"]}
    assert (codes[MINE], codes[EVERYONE]) == ("tenant", "platform")


@pytest.mark.case("LIV-P03")
def test_liv_p03(ui: Ui, pipe: Pipe, watch: Watch, screens: Screens) -> None:
    (now,) = pipe.rows("SELECT now() AS at")
    before = pipe.reported()
    page = ui()
    watch(page, r"返回 401")
    banner = page.locator("main .ant-alert-warning").filter(has_text=STOPPED)
    expect(banner).to_have_count(0)

    def refreshed() -> int:
        page.reload()
        quiet(page)
        return banner.count()

    with pipe.misplaced("modelgateway"):
        until(lambda: refreshed() > 0, BEHIND_S, 30)
        expect(banner).to_contain_text(TOPIC)
        print("页面写着：", banner.inner_text())
        screens.take(page, "当天的数停了")
        box = panel(page, "异常记录")
        lines = box.locator("tbody tr.ant-table-row")
        expect(lines.filter(has_text="当天数据停止更新").first).to_be_visible()
        screens.take(page, "异常记录")
        shut(page)
        assert pipe.reported() == before
        stopped = pipe.calls(today())
    until(lambda: refreshed() == 0, SOON_S, 30)
    screens.take(page, "提醒消失了")
    back = pipe.calls(today())
    print("停的时候", stopped, "恢复以后", back)
    assert back >= stopped
    assert pipe.reported()[f"{yesterday()}"] == before[f"{yesterday()}"]
    alerts = pipe.rows(
        "SELECT kind FROM dp_alert WHERE kind = 'behind' AND created_at >= %(t)s", t=now["at"]
    )
    (source,) = pipe.rows("SELECT status FROM dp_source WHERE code = 'modelgateway'")
    assert ([a["kind"] for a in alerts], source["status"]) == (["behind"], "ok")
