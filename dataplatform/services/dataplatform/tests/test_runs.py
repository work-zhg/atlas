"""运行队列：领取、租约、接手、重试。"""

from __future__ import annotations

import asyncio
from datetime import timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
from atlas_dataplatform.db.session import Sessions
from atlas_dataplatform.db.types import utcnow
from atlas_dataplatform.runs import (
    FailureKind,
    Lease,
    LeaseLost,
    NewRun,
    RetryPolicy,
    RunQueue,
    RunStatus,
    TaskRun,
)
from sqlalchemy import update
from world import D

T1, T2, T3, SOURCE = uuid4(), uuid4(), uuid4(), uuid4()


@pytest.fixture
def queue(sessions: Sessions) -> RunQueue:
    return RunQueue(sessions)


async def _batch(queue: RunQueue, *runs: NewRun, priority: int = 100, day: Any = D) -> UUID:
    batch = uuid4()
    async with queue._sessions() as s, s.begin():
        await queue.create(s, batch_uuid=batch, biz_date=day, priority=priority, runs=runs)
    await queue.release_ready()
    return batch


async def _expire(queue: RunQueue) -> None:
    async with queue._sessions() as s, s.begin():
        await s.execute(update(TaskRun).values(lease_until=utcnow() - timedelta(seconds=1)))


async def _run(queue: RunQueue, lease: Lease) -> TaskRun:
    return (await queue.get(lease.run_uuid))[0]


async def test_only_one_worker_gets_it(queue: RunQueue) -> None:
    await _batch(queue, NewRun(T1, None))
    got = []
    # 逐个：没抢到锁的下一轮再来
    for _ in range(3):
        got += await asyncio.gather(*(queue.claim(f"w{i}", 5) for i in range(5)))
    assert sum(len(g) for g in got) == 1


async def test_one_at_a_time_per_source_and_per_task(queue: RunQueue) -> None:
    await _batch(queue, NewRun(T1, SOURCE), NewRun(T2, SOURCE), NewRun(T3, None))
    await _batch(queue, NewRun(T3, None), day=D - timedelta(days=1))
    leases = await queue.claim("w", 10)
    assert {(le.task_uuid, le.biz_date) for le in leases} == {
        (T3, D - timedelta(days=1)),
        (T1, D),
    }, "同一个业务库一路；同一个任务一条，日期早的先"
    assert await queue.claim("w", 10) == []


async def test_priority_beats_date(queue: RunQueue) -> None:
    await _batch(queue, NewRun(T1, None), priority=10, day=D - timedelta(days=90))
    await _batch(queue, NewRun(T2, None), priority=100)
    (lease,) = await queue.claim("w", 1)
    assert lease.task_uuid == T2


async def test_takeover_invalidates_the_old_attempt(queue: RunQueue) -> None:
    await _batch(queue, NewRun(T1, SOURCE))
    (old,) = await queue.claim("w1", 1)
    await queue.note(old, staging="tp_1", external_ref="pod-1", rows_read=7)
    await queue.renew(old)
    assert await queue.claim("w2", 1) == [], "租约还在，别人领不走"
    await _expire(queue)
    (new,) = await queue.claim("w2", 1)
    assert new.attempt_no == 2
    assert new.prior is not None
    assert (new.prior.staging, new.prior.external_ref, new.prior.rows_read) == ("tp_1", "pod-1", 7)
    assert await queue.in_use() == ({"tp_1"}, {"pod-1"}), "还没来得及用，也不能被清掉"
    # 逐个：旧的醒过来，什么都做不了
    for late in (
        queue.renew(old),
        queue.note(old, staging="x"),
        queue.progress(old, rows_written=1),
        queue.begin_publish(old, rows_read=1, rows_written=1, borrowed_from=None),
        queue.fail(old, FailureKind.SQL, "x", copied=False),
    ):
        with pytest.raises(LeaseLost):
            await late
    async with queue._sessions() as s:
        with pytest.raises(LeaseLost):
            await queue.finish(s, old, rows_read=1, rows_written=1)
    _, attempts = await queue.get(new.run_uuid)
    assert [a.outcome for a in attempts] == ["superseded", None]


async def test_publishing_survives_two_takeovers(queue: RunQueue) -> None:
    await _batch(queue, NewRun(T1, None))
    (one,) = await queue.claim("w1", 1)
    await queue.note(one, staging="tp_1")
    await queue.begin_publish(one, rows_read=5, rows_written=5, borrowed_from=D)
    # 逐个：接手的也断了
    for _ in range(2):
        await _expire(queue)
        (lease,) = await queue.claim("w2", 1)
        p = lease.prior
        assert p is not None
        assert (p.publishing, p.staging, p.rows_written, p.borrowed_from) == (True, "tp_1", 5, D)
    assert (await _run(queue, lease)).status == "publishing"


async def test_retries_then_gives_up(queue: RunQueue) -> None:
    await _batch(queue, NewRun(T1, None))
    waits = []
    # 逐个：一次次失败
    for _ in range(3):
        (lease,) = await queue.claim("w", 1)
        before = utcnow()
        assert await queue.fail(lease, FailureKind.TRANSIENT, "抖了一下", copied=False)
        run = await _run(queue, lease)
        assert run.not_before is not None
        waits.append(round((run.not_before - before).total_seconds() / 60))
        assert await queue.claim("w", 1) == [], "没到时间"
        async with queue._sessions() as s, s.begin():
            await s.execute(update(TaskRun).values(not_before=None))
    assert waits == [1, 5, 15]
    (lease,) = await queue.claim("w", 1)
    assert not await queue.fail(lease, FailureKind.TRANSIENT, "还是不行", copied=False)
    run = await _run(queue, lease)
    assert (run.status, run.attempt_no) == ("failed", 4)
    # 人工重跑：重试次数从头算，尝试号接着往上
    async with queue._sessions() as s, s.begin():
        await queue.reset(s, lease.run_uuid, with_downstream=False)
    run, _ = await queue.get(lease.run_uuid)
    assert (run.started_at, run.finished_at) == (None, None), "用时从这次重跑算起"
    await queue.release_ready()
    (again,) = await queue.claim("w", 1)
    assert again.attempt_no == 5
    assert await queue.fail(again, FailureKind.TRANSIENT, "x", copied=False)


@pytest.mark.parametrize(
    ("kind", "copied", "again"),
    [
        (FailureKind.CONFIG, True, False),
        (FailureKind.SQL, False, False),
        (FailureKind.CHECK, False, False),
        (FailureKind.CHECK, True, True),
        (FailureKind.STALLED, False, True),
    ],
)
def test_retry_policy(kind: FailureKind, copied: bool, again: bool) -> None:
    assert (RetryPolicy.next(kind, 0, copied=copied) is not None) is again


async def test_give_back_hands_over_at_once(queue: RunQueue) -> None:
    await _batch(queue, NewRun(T1, None))
    (lease,) = await queue.claim("w1", 1)
    await queue.give_back(lease)
    (again,) = await queue.claim("w2", 1)
    assert again.run_uuid == lease.run_uuid


async def test_standing(queue: RunQueue) -> None:
    batch = await _batch(
        queue, NewRun(T1, None), NewRun(T2, None, frozenset({T1})), NewRun(T3, None)
    )

    async def standing() -> Any:
        async with queue._sessions() as s:
            return (await queue.standing(s, [batch]))[batch]

    assert (await standing()).movable == 2
    leases = {le.task_uuid: le for le in await queue.claim("w", 5)}
    async with queue._sessions() as s, s.begin():
        await queue.finish(s, leases[T1], rows_read=None, rows_written=0)
    await queue.fail(leases[T3], FailureKind.SQL, "x", copied=False)
    st = await standing()
    assert (st.succeeded, st.failed, st.movable) == (1, 1, 1), "等上游的那条已经齐了，还能往前"
    await queue.release_ready()
    (lease,) = await queue.claim("w", 5)
    await queue.fail(lease, FailureKind.SQL, "x", copied=False)
    assert (await standing()).settled
    assert (await _run(queue, lease)).status == RunStatus.FAILED
