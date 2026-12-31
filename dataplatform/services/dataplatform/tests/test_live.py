from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import date, datetime, timedelta
from typing import Any
from uuid import uuid4

import pytest
from atlas_dataplatform.errors import Conflict
from atlas_dataplatform.runs import FailureKind, RunStatus, TaskRun
from atlas_dataplatform.schedule import Batch, BatchKind, LiveCleanup, ScheduleTick
from business import VIEWS, Business
from compute import ComputingWarehouse
from fakes import beijing
from sqlalchemy import select, update
from world import D, World

TODAY = D + timedelta(days=1)
A = uuid4()


@pytest.fixture
async def full(sessions: Any, business: Business) -> AsyncIterator[World]:
    w = await World.build(sessions, business, warehouse=ComputingWarehouse())

    async def run(config: dict[str, Any]) -> str:
        (source,), (sink,) = config["source"], config["sink"]
        name = sink["starrocks.config"]["temporary_partitions"]
        w.warehouse.load(sink["table"], name, business.select(source["query"]))
        return "Succeeded"

    w.kube.run = run
    business.add("tenant", tenant_uuid=A, tenant_name="甲公司")
    business.add("person", tenant_uuid=A, user_uuid=uuid4(), user_name="小王", user_type="member")
    w.clock.now = beijing("2026-12-23 10:00")
    yield w
    await w.aclose()


async def _live(world: World) -> list[Batch]:
    return (await world.dp.schedule.batches(BatchKind.LIVE, offset=0, limit=50))[0]


async def _round(world: World) -> Batch:
    assert await world.dp.schedule.open_live(world.clock()) == [TODAY]
    await world.drive()
    return (await _live(world))[0]


async def _alerts(world: World, kind: str) -> list[str]:
    rows, _ = await world.dp.alerts.list(offset=0, limit=50)
    return [a.message for a in rows if a.kind == kind]


def test_live_dates(world: World) -> None:
    calendar = world.dp.calendar
    assert calendar.live_dates(beijing("2026-12-23 10:00")) == [TODAY]
    assert calendar.live_dates(beijing("2026-12-23 01:59")) == [D, TODAY], "昨天的还没定稿"
    assert calendar.live_dates(beijing("2026-12-23 02:00")) == [TODAY]
    assert calendar.data_until(TODAY, beijing("2026-12-23 10:00")) == beijing("2026-12-23 10:00")
    assert calendar.data_until(D, beijing("2026-12-23 02:00")) == beijing("2026-12-23 00:00")


async def test_opens_one_round_at_a_time(world: World) -> None:
    s, clock = world.dp.schedule, world.clock
    clock.now = beijing("2026-12-23 10:00")
    assert await s.open_live(clock()) == [TODAY]
    clock.forward(minutes=30)
    assert await s.open_live(clock()) == [], "上一轮没算完，不开下一轮"
    await world.drive()
    assert await s.open_live(clock()) == [TODAY]
    await world.drive()
    clock.forward(seconds=299)
    assert await s.open_live(clock()) == [], "从上一轮开始算，没满 5 分钟"
    clock.forward(seconds=1)
    world.dp.settings.live_every_s = 0
    assert await s.open_live(clock()) == [], "0 是关掉"
    world.dp.settings.live_every_s = 300
    assert await s.open_live(clock()) == [TODAY]


async def test_waits_for_every_table_it_reads(world: World) -> None:
    world.business.publish(tuple(v for v in VIEWS if v.name != "agent"))
    await world.dp.catalog.refresh_sources()
    assert await world.dp.schedule.open_live(beijing("2026-12-23 10:00")) == []


async def test_the_nightly_batch_has_the_last_word(world: World) -> None:
    s = world.dp.schedule
    assert await s.open_live(beijing("2026-12-23 01:58")) == [D, TODAY]
    await s.advance()
    (lease,) = await world.dp.queue.claim("w", 1)
    assert (lease.live, lease.biz_date) == (True, D)
    assert await s.open_daily(beijing("2026-12-23 02:00")) == D
    of = {b.biz_date: b.batch_uuid for b in await _live(world)}
    running = await world.statuses(of[D])
    assert sorted(set(running.values())) == [RunStatus.CANCELLED, RunStatus.RUNNING]
    assert set((await world.statuses(of[TODAY])).values()) == {RunStatus.QUEUED, RunStatus.WAITING}
    await s.advance()
    again = await world.dp.queue.claim("w", 50)
    graph = await world.dp.catalog.graph()
    first = graph.tasks[lease.task_uuid].code
    assert first not in {graph.tasks[r.task_uuid].code for r in again}, "同一张表等白天那条跑完"


async def test_failure_waits_for_the_next_round(world: World) -> None:
    s = world.dp.schedule
    await s.open_live(beijing("2026-12-23 10:00"))
    await s.advance()
    while leases := await world.dp.queue.claim("w", 50):
        for lease in leases:
            again = await world.dp.queue.fail(lease, FailureKind.TRANSIENT, "断了", copied=True)
            assert again is False, "不重试"
    await s.advance()
    (batch,) = await _live(world)
    assert batch.status == "stuck"
    assert await _alerts(world, "stuck") == []
    failed = next(iter((await world.runs(batch.batch_uuid)).values()))
    with pytest.raises(Conflict) as refused:
        await s.rerun(failed.run_uuid, with_downstream=True)
    assert refused.value.code == "RUN_LIVE"
    assert await s.open_live(beijing("2026-12-23 10:05")) == [TODAY]


async def test_unchanged_sources_are_not_moved_again(full: World) -> None:
    dp, business = full.dp, full.business
    business.call(beijing("2026-12-23 09:00"), tenant_uuid=A, call_uuid=uuid4(), cost=1)
    first = await _round(full)
    assert {c: r.error for c, r in (await full.runs(first.batch_uuid)).items() if r.error} == {}
    moved = {c["sink"][0]["table"] for c in full.kube.launched}
    assert moved == {"ods_model_call", "ods_user", "ods_tenant"}, "没有行的不起 Pod"
    users = await full.table("ods_user")
    before = await dp.releases.get(users, TODAY)
    assert before is not None
    assert (before.settled, before.data_until) == (False, beijing("2026-12-23 10:00"))

    full.kube.launched.clear()
    full.clock.forward(minutes=5)
    business.call(beijing("2026-12-23 10:03"), tenant_uuid=A, call_uuid=uuid4(), cost=2)
    second = await _round(full)
    assert [c["sink"][0]["table"] for c in full.kube.launched] == ["ods_model_call"]
    after = await dp.releases.get(users, TODAY)
    assert after is not None
    assert (after.rows, after.data_until) == (before.rows, beijing("2026-12-23 10:05"))
    run = (await full.runs(second.batch_uuid))["ods_user"]
    _, (attempt,) = await dp.queue.get(run.run_uuid)
    assert (attempt.rows_read, attempt.rows_written) == (1, 0)
    assert await dp.releases.results(run.run_uuid) == [], "没换就不检查"
    (usage,) = full.warehouse.day("dws_tenant_usage_day", TODAY)
    assert (usage["tenant_name"], usage["call_count"], usage["cost"]) == ("甲公司", 2, 3)

    full.kube.launched.clear()
    full.clock.forward(minutes=5)
    business.tables["person"][0]["user_name"] = "大王"
    await _round(full)
    assert [c["sink"][0]["table"] for c in full.kube.launched] == ["ods_user"], "行数没变，内容变了"
    assert [r["user_name"] for r in full.warehouse.day("ods_user", TODAY)] == ["大王"]


async def test_source_changed_while_copying_is_moved_again(full: World) -> None:
    copy = full.kube.run

    async def rename_after(config: dict[str, Any]) -> str:
        done = await copy(config)
        if config["sink"][0]["table"] == "ods_user":
            full.business.tables["person"][0]["user_name"] += "改"
        return done

    full.kube.run = rename_after
    await _round(full)
    release = await full.dp.releases.get(await full.table("ods_user"), TODAY)
    assert release is not None
    assert release.source_mark is None
    full.kube.run = copy
    full.kube.launched.clear()
    full.clock.forward(minutes=5)
    await _round(full)
    assert "ods_user" in {c["sink"][0]["table"] for c in full.kube.launched}


async def test_the_nightly_batch_always_moves(full: World) -> None:
    await _round(full)
    full.kube.launched.clear()
    full.clock.now = beijing("2026-12-24 02:00")
    assert await full.dp.schedule.open_daily(full.clock()) == TODAY
    await full.drive()
    assert {c["sink"][0]["table"] for c in full.kube.launched} == {"ods_user", "ods_tenant"}
    release = await full.dp.releases.get(await full.table("ods_user"), TODAY)
    assert release is not None
    assert (release.settled, release.data_until) == (True, beijing("2026-12-24 00:00"))


async def test_freshness_shows_until_when(full: World) -> None:
    dp = full.dp
    tick = ScheduleTick(dp.schedule, dp.deadlines, dp.freshness, full.clock)
    await _round(full)
    await tick.execute(None, None)  # type: ignore[arg-type]
    shown = full.warehouse.small["data_freshness"]
    assert {k: v[2:3] + v[4:] for k, v in shown.items()} == {
        "dwd_model_call": ("2026-12-23", "2026-12-23 10:00:00", 0),
        "dws_model_usage_day": ("2026-12-23", "2026-12-23 10:00:00", 0),
        "dws_tenant_usage_day": ("2026-12-23", "2026-12-23 10:00:00", 0),
    }


async def test_a_company_closed_at_noon_stays_in_the_totals(full: World) -> None:
    dp = full.dp
    full.business.call(beijing("2026-12-23 09:00"), tenant_uuid=A, call_uuid=uuid4(), cost=3)
    await _round(full)
    await dp.views.close(A)
    remaining = True
    while remaining:
        _, remaining = await dp.views.purge(A, tables=4)
    full.clock.forward(minutes=5)
    await _round(full)
    (kept,) = full.warehouse.day("dws_tenant_usage_day", TODAY)
    assert (kept["tenant_name"], kept["cost"]) == ("已关闭的企业", 3), "再算一轮，合计还在"
    assert full.warehouse.day("dwd_model_call", TODAY) == []


async def test_a_daytime_release_does_not_hide_a_late_one(full: World) -> None:
    dp = full.dp
    full.clock.now = beijing("2026-12-23 01:58")
    await dp.schedule.open_live(full.clock())
    await full.drive()
    usage = await full.table("dws_model_usage_day")
    assert await dp.releases.get(usage, D) is not None
    await dp.schedule.open_daily(beijing("2026-12-23 02:00"))
    assert await dp.deadlines.overdue(beijing("2026-12-23 07:00")) == ["model_usage"]
    assert "模型用量日汇总" in (await _alerts(full, "late"))[0]


async def test_stopped_updates_are_reported_once(full: World) -> None:
    dp = full.dp
    assert await dp.deadlines.behind(full.clock()) == [], "一轮都没开过"
    await _round(full)
    full.clock.forward(minutes=10)
    assert await dp.deadlines.behind(full.clock()) == []
    full.clock.forward(minutes=2)
    assert await dp.deadlines.behind(full.clock()) == ["model_usage"]
    full.clock.forward(minutes=1)
    assert await dp.deadlines.behind(full.clock()) == ["model_usage"]
    (message,) = await _alerts(full, "behind")
    assert message == "「模型用量与费用」当天的数据停在 12-23 10:00，已 12 分钟没有更新"

    await dp.schedule.open_daily(full.clock())
    assert await dp.deadlines.behind(full.clock()) == [], "凌晨那批在跑，白天的排在后面"
    dp.settings.live_every_s = 0
    async with dp.sessions() as s, s.begin():
        await s.execute(update(Batch).values(status="done"))
    assert await dp.deadlines.behind(full.clock()) == [], "关掉了"


async def test_busy_day_is_not_a_fluctuation(full: World) -> None:
    dp = full.dp
    calls = await full.table("ods_model_call")
    async with dp.sessions() as s, s.begin():
        for n in range(1, 5):
            day = TODAY - timedelta(days=n)
            await dp.releases.register(
                s,
                calls,
                day,
                run_uuid=uuid4(),
                rows=1000,
                borrowed_from=None,
                data_until=dp.calendar.range(day)[1],
            )
    full.business.call(beijing("2026-12-23 09:00"), tenant_uuid=A, call_uuid=uuid4())
    await _round(full)
    assert await _alerts(full, "fluctuation") == [], "当天才过一半，当然比往常少"


async def _opened_on(world: World, kind: BatchKind, day: date, at: datetime) -> None:
    async with world.dp.sessions() as s, s.begin():
        await s.execute(
            update(Batch)
            .where(Batch.kind == kind.value, Batch.biz_date == day)
            .values(created_at=at)
        )


async def test_old_rounds_are_deleted_with_everything_they_left(full: World) -> None:
    dp = full.dp
    await dp.schedule.open_daily(full.clock())
    await full.drive()
    old = await _round(full)
    full.clock.forward(minutes=5)
    new = await _round(full)
    past = full.clock() - timedelta(days=3, minutes=1)
    await _opened_on(full, BatchKind.DAILY, D, past)
    async with dp.sessions() as s, s.begin():
        await s.execute(
            update(Batch).where(Batch.batch_uuid == old.batch_uuid).values(created_at=past)
        )
    gone = (await full.runs(old.batch_uuid))["ods_user"].run_uuid
    assert await dp.releases.results(gone) != []
    await LiveCleanup(dp.schedule, full.clock).execute(None, None)  # type: ignore[arg-type]
    assert [b.batch_uuid for b in await _live(full)] == [new.batch_uuid]
    assert await dp.releases.results(gone) == []
    async with dp.sessions() as s:
        assert old.batch_uuid not in set(await s.scalars(select(TaskRun.batch_uuid)))
    _, total = await dp.schedule.batches(BatchKind.DAILY, offset=0, limit=5)
    assert total == 1, "每天的一直留着"
