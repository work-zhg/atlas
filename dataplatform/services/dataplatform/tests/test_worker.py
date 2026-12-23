"""执行器：把一条任务带到尾；检查不过不换；挂了怎么接手；过去的快照怎么来。"""

from __future__ import annotations

import asyncio
import re
from datetime import date, timedelta
from typing import Any
from uuid import uuid4

from atlas_dataplatform.db.types import utcnow
from atlas_dataplatform.execution.sync import pick_snapshot
from atlas_dataplatform.runs import RunStatus, TaskRun
from atlas_dataplatform.schedule import BackfillPlan
from atlas_dataplatform.warehouse import WarehouseError, WarehouseErrorKind
from fakes import beijing
from sqlalchemy import text, update
from world import D, World

T1, USER, DEPT, KEY, AGENT, THREAD = (uuid4() for _ in range(6))


async def _seed(world: World) -> None:
    b = world.business
    t = {"t": T1}
    await b.execute(
        "INSERT INTO person VALUES (:t, :u, '小王', 'member', :d, '138')",
        t | {"u": USER, "d": DEPT},
    )
    await b.execute("INSERT INTO dept VALUES (:t, :d, '研发部')", t | {"d": DEPT})
    await b.execute("INSERT INTO agent VALUES (:t, :a, '通用助手')", t | {"a": AGENT})
    await b.execute("INSERT INTO thread VALUES (:t, :h, :u, '标题')", t | {"h": THREAD, "u": USER})
    await b.execute(
        "INSERT INTO api_key VALUES (:t, :k, NULL, 'Agent', :a, 'sk')",
        t | {"k": KEY, "a": str(AGENT)},
    )
    await b.call(
        beijing("2026-12-22 10:00"), tenant_uuid=T1, call_uuid=uuid4(), key_uuid=KEY,
        session_key=str(THREAD), cost=2,
    )  # fmt: skip


def _seatunnel(world: World) -> None:
    """Pod 里的 SeaTunnel：按配置去业务库读，写进临时块。"""

    async def run(config: dict[str, Any]) -> str:
        (source,), (sink,) = config["source"], config["sink"]
        async with world.business.engine.connect() as conn:
            rows = (await conn.execute(text(source["query"]))).mappings().all()
        name = sink["starrocks.config"]["temporary_partitions"]
        world.warehouse.load(sink["table"], name, [dict(r) for r in rows])
        return "Succeeded"

    world.kube.run = run


def _transforms(world: World) -> None:
    """加工的结果：分析库是假的，行数、合计和原始数据对得上就行。"""

    def calls(day: date) -> list[dict[str, Any]]:
        return [
            r | {"call_count": 1, "biz_date": day}
            for r in world.warehouse.day("ods_model_call", day)
        ]

    def key(name: str) -> Any:
        return lambda day: [{"tenant_uuid": str(T1), "biz_date": day, name: "x"}]

    world.warehouse.results = {
        "dim_user": key("user_uuid"),
        "dim_agent": key("agent_uuid"),
        "dim_thread": key("thread_uuid"),
        "dwd_model_call": calls,
        "dws_model_usage_day": lambda day: [
            r | {"model": "m", "dept_uuid": "d", "user_uuid": "u", "agent_uuid": "a"}
            for r in calls(day)
        ],
    }


async def _ready(world: World) -> None:
    await _seed(world)
    _seatunnel(world)
    _transforms(world)
    await world.dp.schedule.open_daily(world.clock())


async def test_whole_day_end_to_end(world: World) -> None:
    await _ready(world)
    await world.drive()
    runs = await world.runs()
    assert {c: r.error for c, r in runs.items() if r.status != "succeeded"} == {}
    (call,) = world.warehouse.day("ods_model_call", D)
    assert (call["tenant_uuid"], call["biz_date"], call["cost"]) == (str(T1), D, 2)
    assert world.kube.pods == {}, "跑完就删"
    assert world.kube.secrets == {}
    for name, temps in world.warehouse.staged.items():
        assert temps == {}, name
    assert re.search(r"FROM ods\.ods_model_call AS c", world.warehouse.sql["dwd_model_call"])
    release = await world.dp.releases.get(await world.table("ods_model_call"), D)
    assert (release.rows, release.run_uuid) == (1, runs["ods_model_call"].run_uuid)
    run, (attempt,) = await world.dp.queue.get(runs["ods_model_call"].run_uuid)
    assert (attempt.rows_read, attempt.rows_written, attempt.outcome) == (1, 1, "succeeded")
    checks = {c.code: c.passed for c in await world.dp.releases.results(run.run_uuid)}
    assert checks == dict.fromkeys(["row_count", "primary_key", "tenant_id", "documented"], True)
    dws = await world.dp.releases.results(runs["dws_model_usage_day"].run_uuid)
    assert sum(c.code == "total" for c in dws) == 4


async def test_config_only_reads_the_export(world: World) -> None:
    await _ready(world)
    await world.drive()
    config = next(c for c in world.kube.launched if c["sink"][0]["table"] == "ods_model_call")
    (source,), (sink,) = config["source"], config["sink"]
    assert 'FROM export."model_call" WHERE' in source["query"]
    assert "2026-12-21T16:00:00+00:00" in source["query"]
    assert (source["user"], sink["username"]) == (world.business.spec.account, "dp_sync")
    assert sink["starrocks.config"]["temporary_partitions"].startswith("tp_")


async def test_no_rows_no_pod(world: World) -> None:
    _transforms(world)
    await world.dp.schedule.open_daily(world.clock())
    await world.drive()
    assert (await world.statuses())["ods_model_call"] is RunStatus.SUCCEEDED
    assert world.kube.launched == [], "真的没有数据，不起 Pod"


async def test_bad_rows_are_not_published(world: World) -> None:
    await _ready(world)
    good = world.kube.run

    async def twice(config: dict[str, Any]) -> str:
        await good(config)
        return await good(config) if config["sink"][0]["table"] == "ods_model_call" else "Succeeded"

    world.kube.run = twice
    await world.drive()
    run = (await world.runs())["ods_model_call"]
    assert (run.status, run.failure_kind) == ("queued", "check"), "换个临时块重搬一次"
    assert "源头 1 行，搬过来 2 行" in run.error
    assert "1 组重复" in run.error
    assert world.warehouse.day("ods_model_call", D) == []
    assert world.warehouse.staged["ods_model_call"] == {}, "不合格的丢掉"
    assert (await world.statuses())["dwd_model_call"] is RunStatus.WAITING


async def test_total_mismatch_stops_the_transform(world: World) -> None:
    await _ready(world)
    fine = world.warehouse.results["dwd_model_call"]
    # 一行变两行：主键改过了看不出重复，但总额对不上
    world.warehouse.results["dwd_model_call"] = lambda day: [
        r | {"call_uuid": f"{r['call_uuid']}-{i}"} for r in fine(day) for i in range(2)
    ]
    await world.drive()
    run = (await world.runs())["dwd_model_call"]
    assert (run.status, run.failure_kind) == ("failed", "check"), "加工再算也一样，不重试"
    assert "call_count 加起来是 2，ods_model_call 里是 1" in run.error
    batches, _ = await world.dp.schedule.batches(kind=None, offset=0, limit=1)
    assert batches[0].status == "stuck"


async def test_pod_failure_is_retried_with_the_log_scrubbed(world: World) -> None:
    await _ready(world)

    async def fail(config: dict[str, Any]) -> str:
        for pod in world.kube.pods.values():
            pod.log = f"boom password={config['source'][0]['password']}"
        return "Failed"

    world.kube.run = fail
    await world.drive(rounds=1)
    run = next(r for r in (await world.runs()).values() if r.failure_kind)
    assert (run.status, run.failure_kind) == ("queued", "transient")
    assert "boom password=***" in run.error
    assert world.kube.pods == {}


async def _expire(world: World) -> None:
    async with world.dp.sessions() as s, s.begin():
        await s.execute(update(TaskRun).values(lease_until=utcnow() - timedelta(seconds=1)))


async def _only(world: World, code: str) -> None:
    """只留一个任务可跑，上游都算成功。"""
    run = (await world.runs())[code]
    async with world.dp.sessions() as s, s.begin():
        await s.execute(
            update(TaskRun).where(TaskRun.id != run.id).values(status=RunStatus.SUCCEEDED.value)
        )
        await s.execute(
            update(TaskRun).where(TaskRun.id == run.id).values(status=RunStatus.QUEUED.value)
        )


async def test_takeover_keeps_waiting_for_the_same_pod(world: World) -> None:
    await _ready(world)
    await _only(world, "ods_model_call")
    good = world.kube.run

    async def slow(config: dict[str, Any]) -> str:
        await good(config)
        return "Running"

    world.kube.run = slow
    first = world.worker()
    await first.take()
    while [p.phase for p in world.kube.pods.values()] != ["Running"]:
        await asyncio.sleep(0.01)
    await first.drain(0)
    assert len(world.kube.pods) == 1, "停机不删 Pod"
    (pod,) = world.kube.pods.values()
    pod.phase = "Succeeded"
    second = world.worker()
    assert await second.take() == 1, "交还之后别人马上能领"
    await second.idle()
    run = (await world.runs())["ods_model_call"]
    assert (run.status, run.attempt_no) == ("succeeded", 2)
    assert len(world.kube.launched) == 1, "没有重新搬"
    assert len(world.warehouse.day("ods_model_call", D)) == 1


async def test_transform_takeover_kills_and_recomputes(world: World) -> None:
    await _ready(world)
    await _only(world, "dim_agent")
    world.warehouse.gate = asyncio.Event()
    first = world.worker()
    await first.take()
    while not world.warehouse.labels:
        await asyncio.sleep(0.01)
    (label,) = world.warehouse.labels
    await first.drain(0)
    world.warehouse.gate = None
    second = world.worker()
    await second.take()
    await second.idle()
    assert world.warehouse.killed == [label]
    run = (await world.runs())["dim_agent"]
    assert (run.status, run.attempt_no) == ("succeeded", 2)


async def test_lost_lease_stops_without_cleaning_up(world: World) -> None:
    await _ready(world)
    await _only(world, "dim_agent")
    world.warehouse.gate = asyncio.Event()
    first = world.worker()
    first._renew_every = 0.02
    await first.take()
    while not world.warehouse.labels:
        await asyncio.sleep(0.01)
    await _expire(world)
    (lease,) = await world.dp.queue.claim("other", 5)
    await first.idle()
    world.warehouse.gate = None
    run = (await world.runs())["dim_agent"]
    assert (run.status, run.lease_owner, run.attempt_no) == ("running", "other", 2)
    assert world.warehouse.staged["dim_agent"], "临时块留着，由接手的人处理"
    assert lease.prior is not None


async def test_crash_in_the_middle_of_publishing(world: World) -> None:
    await _ready(world)
    await _only(world, "dim_agent")
    dp, wh = world.dp, world.warehouse
    # 逐个：换之前断、换之后断
    for swapped in (False, True):
        await _only(world, "dim_agent")
        (lease,) = await dp.queue.claim("dead", 1)
        table = await world.table("dim_agent")
        staging = dp.releases.staging(table, D, lease.tag)
        await dp.queue.note(lease, staging=staging.name)
        await dp.releases.stage(staging)
        row = {"tenant_uuid": str(T1), "biz_date": D, "agent_uuid": f"crash-{swapped}"}
        wh.load("dim_agent", staging.name, [row])
        await dp.queue.begin_publish(lease, rows_read=None, rows_written=1, borrowed_from=None)
        if swapped:
            await dp.releases.swap(staging)
        await _expire(world)
        before = dict(wh.labels)
        worker = world.worker()
        await worker.take()
        await worker.idle()
        run = (await world.runs())["dim_agent"]
        assert run.status == "succeeded"
        assert wh.day("dim_agent", D) == [row], "接着换完，不重算"
        assert wh.labels == before
        assert (await dp.releases.get(table, D)).run_uuid == run.run_uuid


async def test_dropped_connection_is_not_a_failure(world: World) -> None:
    from atlas_dataplatform.warehouse import LoadState

    await _ready(world)
    await _only(world, "dim_agent")
    wh = world.warehouse
    real = wh.insert

    async def cut(staging: Any, select: str, label: str) -> None:
        await real(staging, select, label)
        wh.labels[label] = LoadState.RUNNING

        async def later() -> None:
            await asyncio.sleep(0.03)
            wh.labels[label] = LoadState.FINISHED

        asyncio.get_running_loop().create_task(later())
        raise WarehouseError(WarehouseErrorKind.UNREACHABLE, "断了")

    wh.insert = cut  # type: ignore[method-assign]
    worker = world.worker()
    await worker.take()
    await worker.idle()
    run = (await world.runs())["dim_agent"]
    assert (run.status, run.attempt_no) == ("succeeded", 1)


async def test_stalled_pod_is_stopped(world: World) -> None:
    await _ready(world)
    await _only(world, "ods_model_call")

    async def hang(config: dict[str, Any]) -> str:
        return "Pending"

    world.kube.run = hang
    world.dp.settings.stall_after_s = 0
    worker = world.worker()
    await worker.take()
    await worker.idle()
    run = (await world.runs())["ods_model_call"]
    assert (run.status, run.failure_kind) == ("queued", "stalled")
    assert "没有进展" in run.error
    assert world.kube.pods == {}


async def test_missing_column_stops_the_sync(world: World) -> None:
    from dataclasses import replace

    from business import VIEWS

    await _ready(world)
    call = next(v for v in VIEWS if v.name == "model_call")
    less = replace(call, columns=tuple(c for c in call.columns if c.name != "cost"))
    await world.business.publish(tuple(less if v is call else v for v in VIEWS))
    await world.drive()
    run = (await world.runs())["ods_model_call"]
    assert (run.status, run.failure_kind) == ("failed", "config")
    assert "少了列 cost" in run.error


async def _backfill(world: World, first: date, last: date, *tasks: str) -> None:
    plan = BackfillPlan(tasks, first, last, False, "补")
    await world.dp.schedule.backfill(plan, now=world.clock(), operator="甲")


async def test_past_snapshot_borrows_the_nearest_later_one(world: World) -> None:
    await _ready(world)
    await world.drive()
    past = D - timedelta(days=30)
    await _backfill(world, past, past, "ods_user", "ods_model_call")
    launched = len(world.kube.launched)
    await world.drive()
    table = await world.table("ods_user")
    release = await world.dp.releases.get(table, past)
    assert (release.rows, release.borrowed_from) == (1, D)
    (row,) = world.warehouse.day("ods_user", past)
    assert (row["biz_date"], row["user_name"]) == (past, "小王")
    assert len(world.kube.launched) == launched, "不去业务库读现在的"
    # 再补一次同一天：用它自己，仍然写着当初借的是哪天
    await _backfill(world, past, past, "ods_user")
    await world.drive()
    assert (await world.dp.releases.get(table, past)).borrowed_from == D


async def test_borrowed_snapshot_is_not_lent_again(world: World) -> None:
    """借来的只是复制品：原件重跑过之后再补，前面几天都要跟着换成新的。"""
    await _ready(world)
    await world.drive()
    table = await world.table("ods_user")
    first, last = D - timedelta(days=2), D - timedelta(days=1)
    await _backfill(world, first, last, "ods_user")
    await world.drive()
    world.warehouse.day("ods_user", D)[0]["user_name"] = "改过名的小王"
    await _backfill(world, first, last, "ods_user")
    await world.drive()
    # 逐个：就两天
    for day in (first, last):
        assert (await world.dp.releases.get(table, day)).borrowed_from == D
        assert [r["user_name"] for r in world.warehouse.day("ods_user", day)] == ["改过名的小王"]


def test_pick_snapshot_by_whose_day_it_really_is() -> None:
    def d(n: int) -> date:
        return date(2026, 12, n)

    assert pick_snapshot({}, d(5)) is None
    assert pick_snapshot({d(5): d(5), d(6): d(6)}, d(5)) == d(5), "自己的最准"
    assert pick_snapshot({d(3): d(9), d(5): d(9), d(9): d(9)}, d(5)) == d(9), "借来的让位给原件"
    assert pick_snapshot({d(5): d(9), d(20): d(20)}, d(5)) == d(5), "原件清掉了，手上的仍比更远的准"
    assert pick_snapshot({d(1): d(1), d(2): d(2)}, d(5)) == d(2), "后面没有，用之前最近的"


async def test_past_snapshot_without_any_copy_reads_now(world: World) -> None:
    await _seed(world)
    _seatunnel(world)
    past = D - timedelta(days=2)
    await _backfill(world, past, past, "ods_user")
    await world.drive()
    release = await world.dp.releases.get(await world.table("ods_user"), past)
    assert (release.rows, release.borrowed_from) == (1, D)


async def test_backfill_does_not_wipe_what_the_source_already_dropped(world: World) -> None:
    await _ready(world)
    await world.drive()
    await world.business.execute("DELETE FROM model_call")
    await _backfill(world, D, D, "ods_model_call")
    await world.drive()
    run = (await world.runs())["ods_model_call"]
    assert "业务库里只剩 0 行，比已经发布的 1 行少" in run.error
    assert len(world.warehouse.day("ods_model_call", D)) == 1


async def test_closed_tenants_are_left_out(world: World) -> None:
    gone = uuid4()
    await _seed(world)
    await world.business.call(beijing("2026-12-22 11:00"), tenant_uuid=gone, call_uuid=uuid4())
    await world.dp.closed.add(gone)
    _seatunnel(world)
    _transforms(world)
    await world.dp.schedule.open_daily(world.clock())
    await world.drive()
    assert (await world.statuses())["ods_model_call"] is RunStatus.SUCCEEDED
    assert {r["tenant_uuid"] for r in world.warehouse.day("ods_model_call", D)} == {str(T1)}


async def test_rows_without_tenant_are_caught_not_dropped(world: World) -> None:
    await _ready(world)
    await world.dp.closed.add(uuid4())
    await world.business.call(beijing("2026-12-22 11:00"), call_uuid=uuid4())
    await world.drive()
    run = (await world.runs())["ods_model_call"]
    assert "1 行没有企业编号" in run.error


async def test_fluctuation_warns_but_publishes(world: World) -> None:
    await _ready(world)
    table = await world.table("ods_model_call")
    async with world.dp.sessions() as s, s.begin():
        # 逐个：造前几天的发布记录
        for n in range(1, 5):
            await world.dp.releases.register(
                s, table, D - timedelta(days=n), run_uuid=uuid4(), rows=1000, borrowed_from=None
            )
    await world.drive()
    assert (await world.statuses())["ods_model_call"] is RunStatus.SUCCEEDED
    rows, _ = await world.dp.alerts.list(offset=0, limit=10)
    assert [a.kind for a in rows] == ["fluctuation"]
    assert "模型调用 有 1 行，前 4 天平均 1000 行" in rows[0].message


async def test_sweep(world: World) -> None:
    """过期的日期块、没人要的临时块和 Pod；正在用的不动。"""
    from atlas_dataplatform.release import Retention
    from atlas_dataplatform.release.retention import expired

    await _ready(world)
    dp, wh = world.dp, world.warehouse
    table = await world.table("ods_model_call")
    old = date(2025, 10, 31)
    async with dp.sessions() as s, s.begin():
        # 逐个：两天
        for d in (old, date(2025, 11, 1)):
            await dp.releases.register(s, table, d, run_uuid=uuid4(), rows=1, borrowed_from=None)
            wh.live[table.code, f"p{d:%Y%m%d}"] = [{}]
    await _only(world, "ods_agent")
    (lease,) = await dp.queue.claim("w", 1)
    agents = await world.table("ods_agent")
    mine = dp.releases.staging(agents, D, lease.tag)
    await dp.queue.note(lease, staging=mine.name)
    await dp.releases.stage(mine)
    stray = dp.releases.staging(table, D, "stray")
    await dp.releases.stage(stray)
    await Retention(
        dp.sessions, wh, dp.catalog, in_use=dp._staging_in_use
    ).execute(D)  # fmt: skip
    assert list(await dp.releases.snapshot_days(table)) == [date(2025, 11, 1)]
    assert (table.code, "p20251031") not in wh.live
    assert await wh.temps(table.spec()) == []
    assert await wh.temps(agents.spec()) == [mine.name]

    days = [date(2026, 7, 30), date(2026, 7, 31), date(2026, 8, 1), date(2026, 12, 1)]
    assert expired(agents, days, D) == [date(2026, 7, 30)], "90 天以前每月留最后一天"
    whole = await world.table("dim_thread")
    assert expired(whole, days, D) == []


async def test_new_source_column_reaches_backfills_and_reruns(world: World) -> None:
    """业务库当天发版加了列：不等明天的批次，补数据和重跑就用上。"""
    from dataclasses import replace

    from atlas_dataexport import ExportColumn
    from business import VIEWS

    async def add(*names: str) -> None:
        call = next(v for v in VIEWS if v.name == "model_call")
        extra = tuple(ExportColumn(n, n, expr="model") for n in names)
        more = replace(call, columns=call.columns + extra)
        await world.business.publish(tuple(more if v is call else v for v in VIEWS))

    async def columns() -> set[str]:
        return {c.name for c in (await world.table("ods_model_call")).columns}

    await _ready(world)
    await world.drive()
    await add("region")
    await _backfill(world, D, D, "ods_model_call")
    await world.drive()
    assert "region" in await columns()
    assert [r["region"] for r in world.warehouse.day("ods_model_call", D)] == ["qwen"]

    run = (await world.runs())["ods_model_call"]
    await add("region", "channel")
    await world.dp.schedule.rerun(run.run_uuid, with_downstream=False)
    await world.drive()
    assert "channel" in await columns()
    assert [r["channel"] for r in world.warehouse.day("ods_model_call", D)] == ["qwen"]
