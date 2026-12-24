"""RunQueue：运行的唯一入口（c4-model/dataplatform/code-runs.html）。

    调度    create（一个批次一次建完）· release_ready（上游都成功的放行）· reset（重跑）
    执行器  claim · renew · note · progress · begin_publish · finish · fail · give_back

★ 续租、换表、记结果都要带着尝试号，对不上就是已经被别人接走了，抛 LeaseLost，自己的结果作废。
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from datetime import date, timedelta
from typing import Any
from uuid import UUID

from atlas_base import utcnow, uuid7
from atlas_servicekit import affected
from sqlalchemy import Result, and_, func, insert, or_, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from ..db.session import Sessions
from ..errors import Conflict, NotFound
from .model import (
    ACTIVE,
    FailureKind,
    Lease,
    NewRun,
    Outcome,
    PriorAttempt,
    RunAttempt,
    RunStatus,
    RunUpstream,
    Standing,
    TaskRun,
)
from .policy import RetryPolicy

__all__ = ["LEASE_S", "RENEW_EVERY_S", "LeaseLost", "RunQueue"]

LEASE_S = 60
RENEW_EVERY_S = 20

#: 领取时全集群一个一个来：「同一个业务库只有一路」「同一个任务只跑一条」要看全局，
#: 两个执行器同时领会各自都以为没人在跑
_CLAIM_LOCK = 0x64705F636C6D  # "dp_clm"
#: 一次最多看这么多条候选
_CANDIDATES = 200

_ACTIVE = [s.value for s in ACTIVE]


class LeaseLost(Exception):
    """这条已经被别人接走了：停手，不记结果。"""


def _expect(result: Result[Any]) -> None:
    if affected(result) != 1:
        raise LeaseLost


class RunQueue:
    def __init__(self, sessions: Sessions, policy: RetryPolicy | None = None) -> None:
        self._sessions = sessions
        self._policy = policy or RetryPolicy()

    # ───────────────────────────── 调度用

    async def create(
        self,
        session: AsyncSession,
        *,
        batch_uuid: UUID,
        biz_date: date,
        priority: int,
        runs: Sequence[NewRun],
    ) -> None:
        """一个批次的全部运行，和批次在同一个事务里建。"""
        ids = {r.task_uuid: uuid7() for r in runs}
        now = utcnow()
        await session.execute(
            insert(TaskRun),
            [
                {
                    "run_uuid": ids[r.task_uuid],
                    "batch_uuid": batch_uuid,
                    "task_uuid": r.task_uuid,
                    "biz_date": biz_date,
                    "status": (RunStatus.FAILED if r.broken else RunStatus.WAITING).value,
                    "failure_kind": FailureKind.CONFIG.value if r.broken else None,
                    "error": r.broken,
                    "finished_at": now if r.broken else None,
                    "priority": priority,
                    "source_uuid": r.source_uuid,
                    "created_at": now,
                    "updated_at": now,
                }
                for r in runs
            ],
        )
        edges = [
            {
                "run_uuid": ids[r.task_uuid],
                "upstream_run_uuid": ids[up],
                "created_at": now,
                "updated_at": now,
            }
            for r in runs
            for up in r.waits_for
        ]
        if edges:
            await session.execute(insert(RunUpstream), edges)

    async def release_ready(self) -> int:
        """上游都成功的，「等上游」→「排队」。一条 SQL 改一批；改成功的那个副本算数，不用选主。"""
        up = aliased(TaskRun)
        unmet = (
            select(RunUpstream.id)
            .join(up, up.run_uuid == RunUpstream.upstream_run_uuid)
            .where(
                RunUpstream.run_uuid == TaskRun.run_uuid,
                up.status != RunStatus.SUCCEEDED.value,
            )
            .correlate(TaskRun)
        )
        async with self._sessions() as s, s.begin():
            result = await s.execute(
                update(TaskRun)
                .where(TaskRun.status == RunStatus.WAITING.value, ~unmet.exists())
                .values(status=RunStatus.QUEUED.value, not_before=None, updated_at=utcnow())
                .execution_options(synchronize_session=False)
            )
        return affected(result)

    async def reset(self, session: AsyncSession, run_uuid: UUID, *, with_downstream: bool) -> UUID:
        """重跑：这一条改回排队，连下游时下游改回等上游。返回它的批次。"""
        run = await session.scalar(
            select(TaskRun).where(TaskRun.run_uuid == run_uuid).with_for_update()
        )
        if run is None:
            raise NotFound("RUN_NOT_FOUND", "这次运行不存在")
        below = await self._downstream(session, run_uuid) if with_downstream else []
        busy = await session.scalar(
            select(func.count())
            .select_from(TaskRun)
            .where(TaskRun.run_uuid.in_([run_uuid, *below]), TaskRun.status.in_(_ACTIVE))
        )
        if busy:
            raise Conflict("RUN_ACTIVE", "它或它的下游正在跑，等跑完再重跑")
        fresh = {
            "retries": 0,
            "not_before": None,
            "failure_kind": None,
            "error": None,
            "lease_owner": None,
            "lease_until": None,
            "started_at": None,
            "finished_at": None,
            "updated_at": utcnow(),
        }
        # 先改回「等上游」：上游还没成功的话不能直接跑
        await session.execute(
            update(TaskRun)
            .where(TaskRun.run_uuid.in_([run_uuid, *below]))
            .values(status=RunStatus.WAITING.value, **fresh)
            .execution_options(synchronize_session=False)
        )
        return run.batch_uuid

    @staticmethod
    async def _downstream(session: AsyncSession, run_uuid: UUID) -> list[UUID]:
        rows = await session.execute(
            text(
                "WITH RECURSIVE d(run_uuid) AS ("
                " SELECT run_uuid FROM dp_run_upstream WHERE upstream_run_uuid = :r"
                " UNION SELECT u.run_uuid FROM dp_run_upstream u JOIN d"
                " ON u.upstream_run_uuid = d.run_uuid) SELECT run_uuid FROM d"
            ),
            {"r": run_uuid},
        )
        return [r[0] if isinstance(r[0], UUID) else UUID(str(r[0])) for r in rows]

    async def cancel(self, session: AsyncSession, batch_uuids: Iterable[UUID]) -> int:
        """还没跑的、失败了等人处理的都取消（失败原因留着）；正在跑的让它跑完。"""
        result = await session.execute(
            update(TaskRun)
            .where(
                TaskRun.batch_uuid.in_(list(batch_uuids)),
                TaskRun.status.in_(
                    [RunStatus.WAITING.value, RunStatus.QUEUED.value, RunStatus.FAILED.value]
                ),
            )
            .values(status=RunStatus.CANCELLED.value, finished_at=utcnow(), updated_at=utcnow())
            .execution_options(synchronize_session=False)
        )
        return affected(result)

    # ───────────────────────────── 执行器用

    async def claim(self, worker: str, slots: int) -> list[Lease]:
        """领几条：排队的，和租约到期没人续的。先补每天的批次，再按日期先后。"""
        if slots <= 0:
            return []
        now = utcnow()
        async with self._sessions() as s, s.begin():
            if not await s.scalar(select(func.pg_try_advisory_xact_lock(_CLAIM_LOCK))):
                return []  # 别的执行器正在领，下一轮再来
            waiting = and_(
                TaskRun.status == RunStatus.QUEUED.value,
                or_(TaskRun.not_before.is_(None), TaskRun.not_before <= now),
            )
            expired = and_(TaskRun.status.in_(_ACTIVE), TaskRun.lease_until < now)
            rows = list(
                await s.scalars(
                    select(TaskRun)
                    .where(or_(waiting, expired))
                    .order_by(TaskRun.priority.desc(), TaskRun.biz_date, TaskRun.id)
                    .limit(_CANDIDATES)
                    .with_for_update(skip_locked=True)
                )
            )
            busy = await s.execute(
                select(TaskRun.run_uuid, TaskRun.task_uuid, TaskRun.source_uuid).where(
                    TaskRun.status.in_(_ACTIVE)
                )
            )
            picked = _pick(rows, [tuple(r) for r in busy], slots)
            prior = await self._prior(s, picked)
            until = now + timedelta(seconds=LEASE_S)
            for run in picked:
                old = prior.get(run.run_uuid)
                run.attempt_no += 1
                # 正在换上去时断的，仍然是「正在换上去」：再断一次，下一个接手的也知道
                if old is None or not old.publishing:
                    run.status = RunStatus.RUNNING.value
                run.lease_owner, run.lease_until = worker, until
                run.progress_at = now
                run.started_at = run.started_at or now
                # ★ 上一次的临时块、Pod 名字抄到自己名下：定时清理只认当前这次尝试的，
                #   不抄的话，接手的人还没来得及用就可能被清掉
                s.add(
                    RunAttempt(
                        run_uuid=run.run_uuid,
                        attempt_no=run.attempt_no,
                        worker=worker,
                        staging=old.staging if old else None,
                        external_ref=old.external_ref if old else None,
                        rows_read=old.rows_read if old else None,
                        rows_written=old.rows_written if old else None,
                        borrowed_from=old.borrowed_from if old else None,
                    )
                )
            return [
                Lease(
                    run_uuid=r.run_uuid,
                    batch_uuid=r.batch_uuid,
                    task_uuid=r.task_uuid,
                    biz_date=r.biz_date,
                    attempt_no=r.attempt_no,
                    owner=worker,
                    prior=prior.get(r.run_uuid),
                )
                for r in picked
            ]

    @staticmethod
    async def _prior(s: AsyncSession, runs: Sequence[TaskRun]) -> dict[UUID, PriorAttempt]:
        """从别人手里接过来的：上一次尝试记下的名字。"""
        taken = {
            r.run_uuid: (r.attempt_no, r.status == RunStatus.PUBLISHING.value)
            for r in runs
            if r.status != RunStatus.QUEUED.value
        }
        if not taken:
            return {}
        rows = await s.scalars(
            select(RunAttempt).where(
                RunAttempt.run_uuid.in_(list(taken)), RunAttempt.outcome.is_(None)
            )
        )
        out = {}
        for a in rows:
            attempt_no, publishing = taken[a.run_uuid]
            a.outcome, a.finished_at = Outcome.SUPERSEDED.value, utcnow()
            if a.attempt_no == attempt_no:
                out[a.run_uuid] = PriorAttempt(
                    attempt_no,
                    a.staging,
                    a.external_ref,
                    publishing,
                    rows_read=a.rows_read,
                    rows_written=a.rows_written,
                    borrowed_from=a.borrowed_from,
                )
        return out

    def _mine(self, lease: Lease) -> Any:
        return and_(
            TaskRun.run_uuid == lease.run_uuid,
            TaskRun.attempt_no == lease.attempt_no,
            TaskRun.status.in_(_ACTIVE),
        )

    async def _update_run(self, s: AsyncSession, lease: Lease, **values: Any) -> None:
        _expect(
            await s.execute(
                update(TaskRun)
                .where(self._mine(lease))
                .values(updated_at=utcnow(), **values)
                .execution_options(synchronize_session=False)
            )
        )

    async def _update_attempt(self, s: AsyncSession, lease: Lease, **values: Any) -> None:
        await s.execute(
            update(RunAttempt)
            .where(RunAttempt.run_uuid == lease.run_uuid, RunAttempt.attempt_no == lease.attempt_no)
            .values(updated_at=utcnow(), **values)
            .execution_options(synchronize_session=False)
        )

    async def renew(self, lease: Lease) -> None:
        async with self._sessions() as s, s.begin():
            until = utcnow() + timedelta(seconds=LEASE_S)
            await self._update_run(s, lease, lease_until=until)

    async def note(
        self,
        lease: Lease,
        *,
        staging: str | None = None,
        external_ref: str | None = None,
        rows_read: int | None = None,
    ) -> None:
        """先记名字，再去做：做完还没记就挂了的话，接手的人不知道有这么个东西。"""
        given = {"staging": staging, "external_ref": external_ref, "rows_read": rows_read}
        async with self._sessions() as s, s.begin():
            await self._update_run(s, lease)
            await self._update_attempt(
                s, lease, **{k: v for k, v in given.items() if v is not None}
            )

    async def progress(self, lease: Lease, *, rows_written: int) -> None:
        """行数在涨就记一笔。"""
        async with self._sessions() as s, s.begin():
            await self._update_run(s, lease, progress_at=utcnow())
            await self._update_attempt(s, lease, rows_written=rows_written)

    async def begin_publish(
        self, lease: Lease, *, rows_read: int | None, rows_written: int, borrowed_from: date | None
    ) -> None:
        """检查过了，马上换上去。连同结果一起记：换到一半断了，接手的人照着它记完。"""
        async with self._sessions() as s, s.begin():
            await self._update_run(s, lease, status=RunStatus.PUBLISHING.value)
            await self._update_attempt(
                s,
                lease,
                rows_read=rows_read,
                rows_written=rows_written,
                borrowed_from=borrowed_from,
            )

    async def finish(
        self, session: AsyncSession, lease: Lease, *, rows_read: int | None, rows_written: int
    ) -> None:
        """和发布记录在同一个事务里记，调用方提交。"""
        now = utcnow()
        await self._update_run(
            session,
            lease,
            status=RunStatus.SUCCEEDED.value,
            lease_owner=None,
            lease_until=None,
            finished_at=now,
            failure_kind=None,
            error=None,
        )
        await self._update_attempt(
            session,
            lease,
            outcome=Outcome.SUCCEEDED.value,
            finished_at=now,
            rows_read=rows_read,
            rows_written=rows_written,
        )

    async def fail(self, lease: Lease, kind: FailureKind, error: str, *, copied: bool) -> bool:
        """返回会不会自动重试。"""
        now = utcnow()
        async with self._sessions() as s, s.begin():
            run = await s.scalar(select(TaskRun).where(self._mine(lease)).with_for_update())
            if run is None:
                raise LeaseLost
            delay = self._policy.next(kind, run.retries, copied=copied)
            run.lease_owner = run.lease_until = None
            run.failure_kind, run.error = kind.value, error[:4000]
            if delay is not None:
                run.status = RunStatus.QUEUED.value
                run.retries += 1
                run.not_before = now + delay
            else:
                run.status, run.finished_at = RunStatus.FAILED.value, now
            await self._update_attempt(
                s, lease, outcome=Outcome.FAILED.value, finished_at=now, error=error[:4000]
            )
        return delay is not None

    async def give_back(self, lease: Lease) -> None:
        """停机交还：租约马上到期，别的执行器立刻能接手，不用等 60 秒。"""
        async with self._sessions() as s, s.begin():
            await self._update_run(s, lease, lease_until=utcnow() - timedelta(seconds=1))

    # ───────────────────────────── 查

    async def standing(
        self, session: AsyncSession, batch_uuids: Iterable[UUID]
    ) -> dict[UUID, Standing]:
        """这几个批次各自跑到哪了。"""
        up = aliased(TaskRun)
        unmet = (
            select(RunUpstream.id)
            .join(up, up.run_uuid == RunUpstream.upstream_run_uuid)
            .where(RunUpstream.run_uuid == TaskRun.run_uuid, up.status != RunStatus.SUCCEEDED.value)
            .correlate(TaskRun)
        )
        movable = or_(
            TaskRun.status.in_([RunStatus.QUEUED.value, *_ACTIVE]),
            and_(TaskRun.status == RunStatus.WAITING.value, ~unmet.exists()),
        )
        rows = await session.execute(
            select(
                TaskRun.batch_uuid,
                func.count(),
                func.count().filter(TaskRun.status == RunStatus.SUCCEEDED.value),
                func.count().filter(TaskRun.status == RunStatus.FAILED.value),
                func.count().filter(movable),
            )
            .where(TaskRun.batch_uuid.in_(list(batch_uuids)))
            .group_by(TaskRun.batch_uuid)
        )
        return {b: Standing(total, ok, bad, moving) for b, total, ok, bad, moving in rows}

    async def find(
        self, session: AsyncSession, batch_uuid: UUID, task_uuids: Iterable[UUID]
    ) -> list[UUID]:
        """这几个任务在这个批次里的运行。"""
        return list(
            await session.scalars(
                select(TaskRun.run_uuid).where(
                    TaskRun.batch_uuid == batch_uuid, TaskRun.task_uuid.in_(list(task_uuids))
                )
            )
        )

    async def failed(self, session: AsyncSession, batch_uuid: UUID) -> list[TaskRun]:
        return list(
            await session.scalars(
                select(TaskRun)
                .where(TaskRun.batch_uuid == batch_uuid, TaskRun.status == RunStatus.FAILED.value)
                .order_by(TaskRun.id)
            )
        )

    async def of_batches(self, batch_uuids: Iterable[UUID]) -> dict[UUID, list[TaskRun]]:
        async with self._sessions() as s:
            rows = await s.scalars(
                select(TaskRun)
                .where(TaskRun.batch_uuid.in_(list(batch_uuids)))
                .order_by(TaskRun.id)
            )
            out: dict[UUID, list[TaskRun]] = {}
            for r in rows:
                out.setdefault(r.batch_uuid, []).append(r)
            return out

    async def waits_for(self, run_uuids: Iterable[UUID]) -> dict[UUID, list[UUID]]:
        """每条运行在等哪几条。"""
        async with self._sessions() as s:
            rows = await s.execute(
                select(RunUpstream.run_uuid, RunUpstream.upstream_run_uuid)
                .where(RunUpstream.run_uuid.in_(list(run_uuids)))
                .order_by(RunUpstream.id)
            )
            out: dict[UUID, list[UUID]] = {}
            for run, up in rows:
                out.setdefault(run, []).append(up)
            return out

    async def get(self, run_uuid: UUID) -> tuple[TaskRun, list[RunAttempt]]:
        async with self._sessions() as s:
            run = await s.scalar(select(TaskRun).where(TaskRun.run_uuid == run_uuid))
            if run is None:
                raise NotFound("RUN_NOT_FOUND", "这次运行不存在")
            attempts = await s.scalars(
                select(RunAttempt)
                .where(RunAttempt.run_uuid == run_uuid)
                .order_by(RunAttempt.attempt_no)
            )
            return run, list(attempts)

    async def in_use(self) -> tuple[set[str], set[str]]:
        """正在跑的尝试记下的临时块名、Pod 名：清理时不能动它们。"""
        async with self._sessions() as s:
            rows = await s.execute(
                select(RunAttempt.staging, RunAttempt.external_ref)
                .join(
                    TaskRun,
                    and_(
                        TaskRun.run_uuid == RunAttempt.run_uuid,
                        TaskRun.attempt_no == RunAttempt.attempt_no,
                    ),
                )
                .where(TaskRun.status.in_(_ACTIVE))
            )
            pairs = [tuple(r) for r in rows]
        return {a for a, _ in pairs if a}, {b for _, b in pairs if b}


def _pick(
    candidates: Sequence[TaskRun],
    busy: Sequence[tuple[UUID, UUID, UUID | None]],
    slots: int,
) -> list[TaskRun]:
    """同一个业务库同时只有一路；同一个任务同时只跑一条（临时块一张表只能有一个，
    「见过的会话」这种在上一版上累加的表，两天一起算会互相盖掉）。

    到期没人续的那条自己也在 busy 里：它占的位子留给它自己。
    """
    held_tasks = {task: run for run, task, _ in busy}
    held_sources = {source: run for run, _, source in busy if source}
    out: list[TaskRun] = []
    for run in candidates:
        if len(out) >= slots:
            break
        if held_tasks.get(run.task_uuid, run.run_uuid) != run.run_uuid:
            continue
        if run.source_uuid and held_sources.get(run.source_uuid, run.run_uuid) != run.run_uuid:
            continue
        held_tasks[run.task_uuid] = run.run_uuid
        if run.source_uuid:
            held_sources[run.source_uuid] = run.run_uuid
        out.append(run)
    return out
