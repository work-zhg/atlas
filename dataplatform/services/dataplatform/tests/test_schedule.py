from __future__ import annotations

import asyncio
from datetime import date, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
from atlas_dataplatform.errors import Conflict, Invalid
from atlas_dataplatform.release import Release
from atlas_dataplatform.runs import FailureKind, RunStatus
from atlas_dataplatform.schedule import BackfillPlan, Batch, BatchKind
from business import Business
from fakes import beijing
from sqlalchemy import update
from world import D, World

SYNCS = {
    "ods_model_call", "ods_api_key", "ods_thread", "ods_agent", "ods_user", "ods_dept",
    "ods_tenant",
}  # fmt: skip
T1 = uuid4()


async def _finish(world: World, *codes: str) -> None:
    dp = world.dp
    graph = await dp.catalog.graph()
    while leases := await dp.queue.claim("w", 50):
        for lease in leases:
            task = graph.tasks[lease.task_uuid]
            if task.code not in codes:
                await dp.queue.fail(lease, FailureKind.SQL, f"{task.code} 坏了", copied=False)
                continue
            async with dp.sessions() as s, s.begin():
                await dp.queue.finish(s, lease, rows_read=1, rows_written=1)
                await dp.releases.register(
                    s,
                    task.table,
                    lease.biz_date,
                    run_uuid=lease.run_uuid,
                    rows=1,
                    borrowed_from=None,
                    data_until=lease.opened_at,
                    settled=not lease.live,
                )


async def _alerts(world: World) -> list[tuple[str, str]]:
    rows, _ = await world.dp.alerts.list(offset=0, limit=50)
    return [(a.kind, a.message) for a in rows]


async def test_first_batch_waits_for_the_sources(sessions: Any, business: Business) -> None:
    world = await World.build(sessions, business, registered=False)
    try:
        s = world.dp.schedule
        assert await s.open_daily(world.clock()) is None
        assert await world.dp.deadlines.overdue(beijing("2026-12-23 07:00")) == []
        await world.dp.catalog.register_source(business.spec)
        assert await s.open_daily(world.clock()) == D
        assert not [a for a in await _alerts(world) if a[0] != "source"]
        batches, _ = await s.batches(BatchKind.DAILY, offset=0, limit=1)
        async with world.dp.sessions() as session:
            standing = await world.dp.queue.standing(session, [batches[0].batch_uuid])
        assert standing[batches[0].batch_uuid].failed == 0
    finally:
        await world.aclose()


async def test_opens_once_and_catches_up(world: World) -> None:
    s = world.dp.schedule
    assert await s.open_daily(beijing("2026-12-23 01:00")) == date(2026, 12, 21), "没到点：开前天的"
    assert await s.open_daily(beijing("2026-12-23 01:00")) is None
    opened = await asyncio.gather(*(s.open_daily(world.clock()) for _ in range(4)))
    assert sorted(str(o) for o in opened) == ["2026-12-22", "None", "None", "None"]
    late = beijing("2026-12-26 09:00")
    days = [await s.open_daily(late) for _ in range(4)]
    assert days == [date(2026, 12, 23), date(2026, 12, 24), date(2026, 12, 25), None]


async def test_downstream_waits_for_every_upstream(world: World) -> None:
    s = world.dp.schedule
    await s.open_daily(world.clock())
    await s.advance()
    st = await world.statuses()
    assert {c for c, v in st.items() if v is RunStatus.QUEUED} == SYNCS
    await _finish(world, *SYNCS - {"ods_dept"})
    await s.advance()
    st = await world.statuses()
    assert st["ods_dept"] is RunStatus.FAILED
    assert st["dim_user"] is RunStatus.WAITING, "部门没好，人员维度不能拿昨天的部门去拼"
    assert {st["dim_agent"], st["dim_tenant"], st["dim_thread"]} == {RunStatus.QUEUED}
    batches, _ = await s.batches(offset=0, limit=1)
    assert batches[0].status == "running"
    await _finish(world, "dim_agent", "dim_tenant", "dim_thread")
    await s.advance()
    batches, _ = await s.batches(offset=0, limit=1)
    assert batches[0].status == "stuck"
    ((kind, message),) = await _alerts(world)
    assert kind == "stuck"
    assert "1 个任务失败" in message
    assert "ods_dept 坏了" in message
    await s.advance()
    assert len(await _alerts(world)) == 1, "停住只说一次"

    await s.rerun((await world.runs())["ods_dept"].run_uuid, with_downstream=True)
    await s.advance()
    st = await world.statuses()
    assert st["ods_dept"] is RunStatus.QUEUED
    assert st["ods_user"] is RunStatus.SUCCEEDED
    for codes in (["ods_dept"], ["dim_user"], ["dwd_model_call"], ["dws_model_usage_day"],
                  ["dws_tenant_usage_day"]):  # fmt: skip
        await _finish(world, *codes)
        await s.advance()
    batches, _ = await s.batches(offset=0, limit=1)
    assert batches[0].status == "done"


async def test_duration_counts_from_the_last_rerun(world: World) -> None:
    s = world.dp.schedule

    async def batch() -> Batch:
        return (await s.batches(offset=0, limit=1))[0][0]

    await s.open_daily(world.clock())
    await s.advance()
    first = await batch()
    assert first.opened_at == first.created_at
    await _finish(world, *SYNCS - {"ods_dept"})
    await s.rerun((await world.runs())["ods_dept"].run_uuid, with_downstream=True)
    assert (await batch()).opened_at == first.created_at, "批次还没跑完，仍算同一次"
    await s.advance()
    await _finish(world, *SYNCS - {"ods_dept"})
    await s.advance()
    await _finish(world, "dim_agent", "dim_tenant", "dim_thread")
    await s.advance()
    stuck = await batch()
    assert stuck.finished_at is not None
    await s.rerun((await world.runs())["ods_dept"].run_uuid, with_downstream=True)
    again = await batch()
    assert again.finished_at is None
    assert again.opened_at >= stuck.finished_at


async def test_rerun_refuses_while_running(world: World) -> None:
    s = world.dp.schedule
    await s.open_daily(world.clock())
    await s.advance()
    await world.dp.queue.claim("w", 1)
    running = next(r for r in (await world.runs()).values() if r.status == "running")
    with pytest.raises(Conflict):
        await s.rerun(running.run_uuid, with_downstream=False)


async def test_missing_upstream_table_fails_only_its_downstream(world: World) -> None:
    from business import VIEWS

    await world.dp.schedule.open_daily(beijing("2026-12-22 02:00"))
    await world.drive()
    world.business.publish(tuple(v for v in VIEWS if v.name != "agent"))
    await world.dp.schedule.open_daily(world.clock())
    runs = await world.runs()
    assert "ods_agent" not in runs
    assert (runs["dim_agent"].status, runs["dim_agent"].failure_kind) == ("failed", "config")
    assert "ods_agent" in runs["dim_agent"].error
    await world.dp.schedule.advance()
    assert (await world.statuses())["ods_model_call"] is RunStatus.QUEUED, "别的照跑"


async def test_late_topic_is_reported_once(world: World) -> None:
    s = world.dp.schedule
    await s.open_daily(world.clock())
    assert await world.dp.deadlines.overdue(beijing("2026-12-23 06:59")) == []
    assert await world.dp.deadlines.overdue(beijing("2026-12-23 07:00")) == ["model_usage"]
    assert await world.dp.deadlines.overdue(beijing("2026-12-23 07:01")) == ["model_usage"]
    ((kind, message),) = await _alerts(world)
    assert kind == "late"
    assert "模型用量日汇总" in message


async def test_first_batch_opened_past_the_deadline_is_not_late(world: World) -> None:
    s = world.dp.schedule
    await s.open_daily(beijing("2026-12-23 15:00"))
    assert await world.dp.deadlines.overdue(beijing("2026-12-23 15:01")) == []
    assert await _alerts(world) == []
    await s.open_daily(beijing("2026-12-24 02:00"))
    assert await world.dp.deadlines.overdue(beijing("2026-12-24 07:00")) == ["model_usage"]


async def _release_all(world: World, *days: date, codes: set[str] | None = None) -> None:
    tables = await world.dp.catalog.tables()
    async with world.dp.sessions() as s, s.begin():
        for code, t in tables.items():
            for d in days if codes is None or code in codes else ():
                await world.dp.releases.register(
                    s,
                    t,
                    d,
                    run_uuid=uuid4(),
                    rows=1,
                    borrowed_from=None,
                    data_until=world.dp.calendar.range(d)[1],
                )


async def test_backfill_one_day_at_a_time(world: World) -> None:
    s = world.dp.schedule
    first = D - timedelta(days=3)
    plan = BackfillPlan(("dwd_model_call",), first, first + timedelta(days=1), True, "口径改了")
    with pytest.raises(Invalid) as missing:
        await s.backfill(plan, now=world.clock(), operator="甲")
    assert set(missing.value.details["tables"]) == {
        "ods_model_call", "ods_api_key", "dim_user", "dim_agent", "dim_tenant", "dim_thread",
    }  # fmt: skip
    await _release_all(world, first, first + timedelta(days=1), codes={"ods_model_call",
        "ods_api_key", "dim_user", "dim_agent", "dim_tenant"})  # fmt: skip
    await _release_all(world, D, codes={"dim_thread"})
    backfill, tasks = await s.backfill(plan, now=world.clock(), operator="甲")
    assert len(tasks) == 3
    await s.advance()
    batches, total = await s.batches(BatchKind.BACKFILL, offset=0, limit=10)
    assert (total, batches[0].biz_date, batches[0].priority) == (1, first, 10)
    await s.open_daily(world.clock())
    await s.advance()
    (lease,) = await world.dp.queue.claim("w", 1)
    assert lease.biz_date == D
    await world.dp.queue.give_back(lease)

    b = batches[0].batch_uuid
    assert set(await world.runs(b)) == {
        "dwd_model_call", "dws_model_usage_day", "dws_tenant_usage_day",
    }  # fmt: skip
    await _only(world, b)
    await s.advance()
    batches, total = await s.batches(BatchKind.BACKFILL, offset=0, limit=10)
    assert (total, batches[0].biz_date) == (2, first + timedelta(days=1)), "上一天好了才开下一天"
    await _only(world, batches[0].batch_uuid)
    await s.advance()
    await s.advance()
    ((done, _),), _ = await s.backfills(offset=0, limit=10)
    assert (done.backfill_uuid, done.status) == (backfill.backfill_uuid, "done")


async def _only(world: World, batch_uuid: UUID) -> None:
    from atlas_dataplatform.runs import TaskRun

    async with world.dp.sessions() as s, s.begin():
        await s.execute(
            update(TaskRun).where(TaskRun.batch_uuid == batch_uuid).values(status="succeeded")
        )


async def test_backfill_limits(world: World) -> None:
    s, now = world.dp.schedule, world.clock()
    for plan in (
        BackfillPlan(("dim_user",), D, D - timedelta(days=1), True, "x"),
        BackfillPlan(("dim_user",), D, D + timedelta(days=1), True, "x"),
        BackfillPlan(("dim_user",), D - timedelta(days=500), D, True, "x"),
        BackfillPlan(("nope",), D, D, True, "x"),
        BackfillPlan((), D, D, True, "x"),
    ):
        with pytest.raises(Invalid):
            await s.backfill(plan, now=now, operator="甲")


async def test_cancel_backfill(world: World) -> None:
    s = world.dp.schedule
    plan = BackfillPlan(tuple(SYNCS), D - timedelta(days=5), D, False, "补")
    backfill, _ = await s.backfill(plan, now=world.clock(), operator="甲")
    await s.advance()
    await s.advance()
    leases = await world.dp.queue.claim("w", 1)
    assert len(leases) == 1, "一个业务库同时只有一路"
    await s.cancel(backfill.backfill_uuid)
    await s.advance()
    st = await world.statuses()
    assert sorted(st.values()) == ["cancelled"] * 6 + ["running"], "正在跑的让它跑完"
    async with world.dp.sessions() as db, db.begin():
        await world.dp.queue.finish(db, leases[0], rows_read=0, rows_written=0)
    await s.advance()
    batches, total = await s.batches(offset=0, limit=10)
    assert (total, batches[0].status) == (1, "cancelled"), "后面的日期不再开"
    with pytest.raises(Conflict):
        await s.cancel(backfill.backfill_uuid)


async def test_recount_reruns_when_rows_arrived_later(world: World) -> None:
    s = world.dp.schedule
    world.business.call(beijing("2026-12-22 10:00"), tenant_uuid=T1, call_uuid=uuid4())
    await s.open_daily(world.clock())
    await s.advance()
    first = (await s.batches(offset=0, limit=1))[0][0].batch_uuid
    await _only(world, first)
    await s.advance()
    world.warehouse.live["ods_model_call", "p20261222"] = [{"tenant_uuid": str(T1)}]
    assert await s.recount() == [], "第二天还没开，不急着对"
    world.business.call(beijing("2026-12-22 23:59"), tenant_uuid=T1, call_uuid=uuid4())
    await s.open_daily(beijing("2026-12-24 02:00"))
    assert await s.recount() == [D]
    assert await s.recount() == [], "对过了"
    st = await world.statuses(first)
    assert st["ods_model_call"] is RunStatus.WAITING
    assert st["dws_model_usage_day"] is RunStatus.WAITING
    assert st["ods_user"] is RunStatus.SUCCEEDED, "不相干的不动"
    assert "由 1 行变为 2 行" in (await _alerts(world))[0][1]


async def test_recount_ignores_closed_tenants_and_shrinking(world: World) -> None:
    s = world.dp.schedule
    gone = uuid4()
    world.business.call(beijing("2026-12-22 10:00"), tenant_uuid=gone, call_uuid=uuid4())
    await world.dp.closed.add(gone)
    await s.open_daily(world.clock())
    first = (await s.batches(offset=0, limit=1))[0][0].batch_uuid
    await _only(world, first)
    await s.advance()
    await s.open_daily(beijing("2026-12-24 02:00"))
    assert await s.recount() == []


async def test_freshness_moves_only_when_the_whole_topic_is_out(world: World) -> None:
    dp = world.dp
    tables = (await dp.schedule.topic_tables())["model_usage"]
    assert await dp.schedule.freshness_groups() == [tables], "都是每几分钟更新的，算一组"
    assert {t.code for t in tables} == {
        "dwd_model_call", "dws_model_usage_day", "dws_tenant_usage_day",
    }  # fmt: skip
    await _release_all(world, D, codes={"dwd_model_call"})
    assert await dp.freshness.refresh(tables) is None
    assert world.warehouse.small == {}
    await _release_all(world, D, codes={"dws_model_usage_day", "dws_tenant_usage_day"})
    assert await dp.freshness.refresh(tables) == D
    shown = world.warehouse.small["data_freshness"]
    assert shown["dws_model_usage_day"][1:3] == ("模型用量日汇总", "2026-12-22")
    assert shown["dws_model_usage_day"][4:] == ("2026-12-23 00:00:00", 1)
    assert shown["dws_tenant_usage_day"][4:] == ("2026-12-23 00:00:00", 1)
    world.warehouse.small.clear()
    await dp.freshness.refresh(tables)
    assert world.warehouse.small == {}, "没变化就不写"
    async with dp.sessions() as s, s.begin():
        await s.execute(update(Release).values(released_at=beijing("2026-12-23 09:00")))
    await dp.freshness.refresh(tables)
    assert world.warehouse.small["data_freshness"], "重跑过，发布时间变了"
