from __future__ import annotations

import re
import time
from collections.abc import Callable

import pytest
from atlas_itest.browser import PageProblems, Screens
from atlas_itest.kit import until
from atlas_itest.walk import quiet
from conftest import (
    CHAIN,
    PROXY,
    SYNC,
    USAGE,
    Pipe,
    drawer,
    panel,
    rerun,
    shut,
    task,
    yesterday,
)
from playwright.sync_api import Page, expect

Ui = Callable[..., Page]
Watch = Callable[..., PageProblems]
RETRIED_S = 1800
WORKER = "atlas-dataplatform-worker"


@pytest.mark.case("RUN-P01")
def test_run_p01(ui: Ui, pipe: Pipe, watch: Watch, screens: Screens) -> None:
    day = yesterday()
    batch = pipe.batch(day)
    old, before = pipe.runs(batch), pipe.reported()
    print("原来的数：", before[f"{day}"], "业务库里：", pipe.counted(day))
    kept = {t: pipe.checked(old[t]["run_uuid"]) for t in CHAIN}
    (now,) = pipe.rows("SELECT now() AS at")
    page = ui(f"?batch={batch}")
    watch(page)
    rerun(page, SYNC)
    screens.take(page, "已提交")
    went, calls = pipe.follow(batch, day)
    print("经过的状态：", went, "期间报表里的次数：", calls)
    assert all(states[-1] == "succeeded" for states in went.values())
    assert "running" in went[SYNC]
    assert went[USAGE][0] == "waiting"
    assert calls == {before[f"{day}"][0]}
    new = pipe.runs(batch)
    tries = {new[t]["attempt_no"] - old[t]["attempt_no"] for t in CHAIN}
    assert tries == {1}
    assert pipe.reported() == before
    assert {t: pipe.checked(new[t]["run_uuid"]) for t in CHAIN} == kept
    page.reload()
    task(drawer(page), SYNC).locator(".ant-table-row-expand-icon").click()
    expect(page.locator(".ant-table-expanded-row").first).to_contain_text("数据校验")
    screens.take(page, "全部完成")
    released = pipe.rows(
        "SELECT r.released_at FROM dp_release r JOIN dp_table t ON t.table_uuid = r.table_uuid"
        " WHERE t.code = 'dws_model_usage_day' AND r.biz_date = %(d)s",
        d=day,
    )
    assert len(released) == 1 and released[0]["released_at"] > now["at"]
    audits = pipe.db.rows(
        "atlas_opscenter",
        "SELECT action, module, result, operator_name FROM ops_audit"
        " WHERE at >= %(t)s AND target LIKE %(r)s",
        t=now["at"],
        r=f"%{old[SYNC]['run_uuid']}/rerun%",
    )
    print("运营审计：", audits)
    assert [a["result"] for a in audits] == ["OK"]


@pytest.mark.case("RUN-P03")
def test_run_p03(ui: Ui, pipe: Pipe, watch: Watch, screens: Screens) -> None:
    day = yesterday()
    batch, before = pipe.batch(day), pipe.reported()
    old = pipe.runs(batch)[SYNC]
    page = ui(f"?batch={batch}")
    watch(page)
    rerun(page, SYNC)
    until(lambda: pipe.runs(batch)[SYNC]["status"] == "running", 120, 1)
    until(lambda: bool(pipe.pods()), 60, 1)
    print("同步 Pod：", len(pipe.pods()), "个；删掉执行器")
    began = time.monotonic()
    pipe.cluster.kubectl(f"-n atlas-system delete pod -l app={WORKER} --grace-period=0 --force")
    pipe.cluster.kubectl(f"-n atlas-system rollout status deployment {WORKER} --timeout=300s")
    went, calls = pipe.follow(batch, day)
    print(f"{time.monotonic() - began:.0f} 秒后做完，状态：", went, "期间报表里的次数：", calls)
    assert all(states[-1] == "succeeded" for states in went.values())
    assert calls == {before[f"{day}"][0]}
    assert pipe.reported() == before
    tries = [
        a for a in pipe.run(old["run_uuid"])["attempts"] if a["attempt_no"] > old["attempt_no"]
    ]
    print("各次执行：", [(a["attempt_no"], a["outcome"], a["rows_written"]) for a in tries])
    page.reload()
    task(drawer(page), SYNC).locator(".ant-table-row-expand-icon").click()
    expect(page.locator(".ant-table-expanded-row").first).to_contain_text("数据校验")
    screens.take(page, "重启以后做完了")
    until(lambda: not pipe.pods(), 60, 2)
    assert len(tries) > 1, "只看到一次执行"


@pytest.mark.case("RUN-P02")
def test_run_p02(ui: Ui, pipe: Pipe, watch: Watch, screens: Screens) -> None:
    day = yesterday()
    batch, before = pipe.batch(day), pipe.reported()
    old = pipe.runs(batch)[SYNC]
    (now,) = pipe.rows("SELECT now() AS at")
    page = ui(f"?batch={batch}")
    watch(page, r"返回 401")
    unlike = []
    with pipe.misplaced("modelgateway"):
        rerun(page, SYNC)
        until(lambda: pipe.runs(batch)[SYNC]["retry_at"] is not None, 180, 2)
        page.reload()
        quiet(page)
        line = task(drawer(page), SYNC)
        said = line.inner_text().replace("\n", " ")
        print("任务写着：", said)
        if not re.search("临时故障.*自动重试", said):
            unlike.append(f"没有写临时故障、将自动重试，写的是：{said}")
        screens.take(page, "等着重试")
        shut(page)
        alert = page.locator("main .ant-alert-error").filter(has_text="业务库")
        expect(alert).to_contain_text("连接失败")
        print("页面最上面：", alert.inner_text().replace("\n", " "))
        screens.take(page, "哪个业务库连不上")
        began = time.monotonic()
        until(lambda: pipe.runs(batch)[SYNC]["status"] == "failed", RETRIED_S, 10)
        print(f"{(time.monotonic() - began) / 60:.0f} 分钟后变成失败")
        until(lambda: pipe.ops.get(f"{PROXY}/batches/{batch}")["status"] == "stuck", 60, 2)
        run = pipe.run(old["run_uuid"])
        tries = [a for a in run["attempts"] if a["attempt_no"] > old["attempt_no"]]
        assert [a["outcome"] for a in tries] == ["failed"] * 4
        page.goto(f"{page.url.split('?')[0]}?batch={batch}")
        task(drawer(page), SYNC).locator(".ant-table-row-expand-icon").click()
        inside = page.locator(".ant-table-expanded-row").first
        expect(inside).to_contain_text(re.compile("连接|连不上|解析"))
        screens.take(page, "失败的原因")
        shut(page)
        box = panel(page, "异常记录")
        lines = box.locator("tbody tr.ant-table-row")
        today = f"{day}"
        for kind in ("业务库异常", "任务失败"):
            expect(lines.filter(has_text=kind).filter(has_text=today).first).to_be_visible()
        screens.take(page, "异常记录")
        lines.filter(has_text="任务失败").first.get_by_text("查看任务").click()
        expect(drawer(page)).to_contain_text(f"{day} 每日同步")
        assert pipe.reported() == before
    rerun(page, SYNC)
    went, calls = pipe.follow(batch, day)
    print("改回以后：", went, calls)
    assert all(states[-1] == "succeeded" for states in went.values())
    assert pipe.reported() == before
    page.goto(f"{page.url.split('?')[0]}")
    quiet(page)
    expect(page.locator("main .ant-alert-error").filter(has_text="业务库")).to_have_count(0)
    screens.take(page, "提示消失了")
    alerts = pipe.rows(
        "SELECT kind FROM dp_alert WHERE batch_uuid = %(b)s AND created_at >= %(t)s",
        b=batch,
        t=now["at"],
    )
    (source,) = pipe.rows("SELECT status FROM dp_source WHERE code = 'modelgateway'")
    assert ([a["kind"] for a in alerts], source["status"]) == (["stuck"], "ok")
    assert unlike == []
