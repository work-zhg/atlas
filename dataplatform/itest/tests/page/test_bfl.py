from __future__ import annotations

import re
import time
from collections.abc import Callable
from datetime import date, timedelta
from typing import Any

import pytest
from atlas_itest.browser import PageProblems, Screens, button, choose, labelled, pick, row_action
from atlas_itest.kit import until
from atlas_itest.walk import quiet
from conftest import CHAIN, PROXY, SYNC, Pipe, drawer, panel, shut, yesterday
from playwright.sync_api import Locator, Page, expect

Ui = Callable[..., Page]
Watch = Callable[..., PageProblems]
BUSY_S = 600


def fill(page: Page, first: date, last: date, reason: str) -> None:
    button(page, "补数").click()
    form = drawer(page)
    for at, day in enumerate((first, last)):
        entry = form.locator(".ant-picker-range input").nth(at)
        entry.click()
        entry.fill(f"{day}")
        page.keyboard.press("Enter")
        page.wait_for_timeout(300)
    choose(page, labelled(page, "数据表"), SYNC, f"{SYNC}（原始）")
    form.locator(".ant-drawer-title").click()
    form.locator("textarea").first.fill(reason)
    expect(form.get_by_role("checkbox")).to_be_checked()


def listed(page: Page, batch: str) -> Locator:
    page.reload()
    quiet(page)
    pick(page, "类型", "补数")
    quiet(page)
    found = page.locator(f"main tbody tr[data-row-key='{batch}']")
    expect(found).to_have_count(1)
    return found


def mine(pipe: Pipe, reason: str) -> dict[str, Any]:
    (kept,) = pipe.rows("SELECT * FROM dp_backfill WHERE reason = %(r)s", r=reason)
    return kept


@pytest.mark.case("BFL-P01")
def test_bfl_p01(ui: Ui, pipe: Pipe, case_id: str, watch: Watch, screens: Screens) -> None:
    day = yesterday() - timedelta(days=6)
    reason = f"集成测试 {case_id} {time.strftime('%m%d%H%M%S')}"
    before, source = pipe.reported(), pipe.counted(day)
    print("那天：", before.get(f"{day}"), "业务库里：", source)
    assert before.get(f"{day}") in source.values()
    page = ui()
    watch(page)
    fill(page, day, day, reason)
    screens.take(page, "填好的补数")
    button(drawer(page), "提交").click()
    expect(page.get_by_text("补数任务已提交")).to_be_visible()
    opened = (
        "SELECT b.batch_uuid::text AS b FROM dp_batch b"
        " JOIN dp_backfill f ON f.backfill_uuid = b.backfill_uuid"
        " WHERE f.reason = %(r)s"
    )
    until(lambda: bool(pipe.rows(opened, r=reason)), 60, 1)
    batch = pipe.rows(opened, r=reason)[0]["b"]
    expect(listed(page, batch)).to_contain_text(f"{day}")
    screens.take(page, "列表里多一行")
    until(lambda: mine(pipe, reason)["status"] == "done", BUSY_S, 3)
    line = listed(page, batch)
    expect(line).to_contain_text("成功")
    expect(line).to_contain_text(f"{len(CHAIN)} / {len(CHAIN)}")
    screens.take(page, "补完了")
    assert pipe.reported() == before
    box = panel(page, "补数记录")
    first = box.locator("tbody tr.ant-table-row").filter(has_text=reason)
    for text in (f"{day}", SYNC, "含下游表", "成功", "管理员"):
        expect(first).to_contain_text(text)
    screens.take(page, "补数记录")
    kept = mine(pipe, reason)
    assert (kept["status"], kept["with_downstream"]) == ("done", True)
    batches = pipe.rows(
        "SELECT kind, status FROM dp_batch WHERE backfill_uuid = %(b)s", b=kept["backfill_uuid"]
    )
    assert [(b["kind"], b["status"]) for b in batches] == [("backfill", "done")]


@pytest.mark.case("BFL-P03")
def test_bfl_p03(ui: Ui, pipe: Pipe, case_id: str, watch: Watch, screens: Screens) -> None:
    first = yesterday() - timedelta(days=6)
    reason = f"集成测试 {case_id} {time.strftime('%m%d%H%M%S')}"
    before = pipe.reported()
    page = ui()
    watch(page)
    fill(page, first, first + timedelta(days=4), reason)
    button(drawer(page), "提交").click()
    expect(page.get_by_text("补数任务已提交")).to_be_visible()

    def done() -> list[str]:
        found = pipe.rows(
            "SELECT biz_date, status FROM dp_batch WHERE backfill_uuid = %(b)s ORDER BY biz_date",
            b=mine(pipe, reason)["backfill_uuid"],
        )
        return [f"{f['biz_date']}" for f in found if f["status"] == "done"]

    until(lambda: bool(done()), BUSY_S, 2)
    box = panel(page, "补数记录")
    line = box.locator("tbody tr.ant-table-row").filter(has_text=reason)
    row_action(page, line, "停止")
    ask = page.locator(".ant-modal-confirm").last
    expect(ask).to_contain_text(re.compile("已完成的日期保留，未开始的日期不再执行"))
    screens.take(page, "停止之前的说明")
    button(ask, "停止").click()
    expect(line).to_contain_text("已停止", timeout=20_000)
    screens.take(page, "已停止")
    shut(page)
    kept = mine(pipe, reason)

    def quieted() -> bool:
        left = pipe.rows(
            "SELECT 1 FROM dp_run r JOIN dp_batch b ON b.batch_uuid = r.batch_uuid"
            " WHERE b.backfill_uuid = %(b)s"
            " AND r.status NOT IN ('succeeded', 'failed', 'cancelled')",
            b=kept["backfill_uuid"],
        )
        return not left

    until(quieted, 120, 2)
    until(lambda: not pipe.pods(), 60, 2)
    page.wait_for_timeout(20_000)
    batches = pipe.ops.get(f"{PROXY}/batches", kind="backfill", limit=50)["data"]
    ours = [b for b in batches if b["backfill_uuid"] == str(kept["backfill_uuid"])]
    print("做过的天：", [(b["biz_date"], b["status"], b["succeeded"]) for b in ours])
    assert 1 <= len(ours) < 5
    page.reload()
    quiet(page)
    screens.take(page, "列表里没有后面几天")
    assert mine(pipe, reason)["status"] == "cancelled"
    assert quieted()
    assert pipe.reported() == before
