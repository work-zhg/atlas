from __future__ import annotations

import contextlib
import logging
from collections.abc import AsyncIterator, Mapping, Sequence
from dataclasses import dataclass, replace
from uuid import UUID, uuid4

from atlas_base import localize
from atlas_engine.contracts.spec import AgentSpec, SubAgentSpec
from atlas_redislock import LockError
from atlas_tenancy import TenantScope
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ..db.models import Run, Thread
from ..domain.run_executor import DispatchRun
from ..errors import ThreadLocked
from ..i18n import t
from ..repositories.run import RunRepository
from ..repositories.thread import ThreadRepository
from ..settings import Settings
from ..stream.relay import EventRelay
from .skill_seeder import SkillSeeder
from .thread_serial import ThreadSerial

logger = logging.getLogger(__name__)

__all__ = [
    "BatchClaims",
    "ChildRun",
    "SubAgentAdmission",
    "SubAgentRejected",
    "SubAgentResult",
    "SubAgentService",
    "SubAgentThreads",
]

_TERMINAL = {"succeeded", "failed", "cancelled", "interrupted"}

_ADMISSION_WAIT_S = 10.0


class SubAgentRejected(RuntimeError):
    pass


class BatchClaims:
    def __init__(self) -> None:
        self._inflight: set[str] = set()

    def claim(self, name: str) -> bool:
        if name in self._inflight:
            return False
        self._inflight.add(name)
        return True

    def release(self, name: str) -> None:
        self._inflight.discard(name)


class SubAgentAdmission:
    def __init__(
        self,
        sessionmaker: async_sessionmaker[AsyncSession],
        settings: Settings,
        relay: EventRelay,
    ) -> None:
        self._sessionmaker = sessionmaker
        self._settings = settings
        self._relay = relay

    @contextlib.asynccontextmanager
    async def admit(self, root_run_id: UUID) -> AsyncIterator[None]:
        lock = self._relay.subagent_admission_lock(TenantScope.require())
        try:
            async with lock.hold(wait_s=_ADMISSION_WAIT_S):
                await self.check(root_run_id)
                yield
        except LockError as exc:
            msg = "同时派 SubAgent 的太多了，这一个没排上。稍后重试，或先自己处理一部分。"
            raise SubAgentRejected(msg) from exc

    async def check(self, root_run_id: UUID) -> None:
        async with self._sessionmaker() as session:
            await self._check(session, root_run_id)

    async def _check(self, session: AsyncSession, root_run_id: UUID) -> None:
        runs = RunRepository(session)
        running = await runs.count_active_subruns()
        if running >= self._settings.subagent_max_running:
            msg = (
                f"当前已有 {running} 个 SubAgent 在执行（上限 "
                f"{self._settings.subagent_max_running}）。稍后重试，"
                f"或先自己处理一部分。"
            )
            raise SubAgentRejected(msg)

        used = await runs.count_subruns_in_tree(root_run_id)
        if used >= self._settings.subagent_max_per_run:
            msg = (
                f"这一轮已派出 {used} 个 SubAgent（含它们再派出去的），达到上限 "
                f"{self._settings.subagent_max_per_run}。剩下的工作请自己完成，"
                f"或在下一轮里继续。"
            )
            raise SubAgentRejected(msg)


class SubAgentThreads:
    def __init__(
        self,
        sessionmaker: async_sessionmaker[AsyncSession],
        parent: Thread,
        seeder: SkillSeeder,
    ) -> None:
        self._sessionmaker = sessionmaker
        self._parent_thread_id = parent.thread_uuid
        self._agent_id = parent.agent_uuid
        self._created_by = parent.created_by_uuid
        self._seeder = seeder

    async def resolve(self, sub: SubAgentSpec, *, fresh: bool) -> UUID:
        async with self._sessionmaker() as session:
            threads = ThreadRepository(session)

            if sub.session_mode == "persistent":
                existing = await threads.find_subagent(self._parent_thread_id, sub.name)
                if existing is not None:
                    if not fresh:
                        return existing.thread_uuid
                    await threads.archive_subagent(existing)

            thread = await threads.create(
                agent_id=self._agent_id,
                title=localize(t("agent.subagentChat", sub_name=sub.name)),
                created_by=self._created_by,
                parent_thread_id=self._parent_thread_id,
                subagent_name=sub.name,
                status="ephemeral" if sub.session_mode == "ephemeral" else "active",
            )
            await self._seeder.seed(thread, sub.skills)
            await session.commit()
            return thread.thread_uuid


@dataclass(frozen=True)
class ChildRun:
    parent_run_id: UUID
    root_run_id: UUID
    depth: int
    agent_version_id: UUID
    created_by: UUID | None
    auth_uid: UUID | None
    auth_subject: str | None
    approval_mode: str | None
    locale: str | None
    timezone: str | None

    @classmethod
    async def of(
        cls,
        session: AsyncSession,
        parent_run_id: UUID,
        *,
        agent_version_id: UUID,
        approval_mode: str | None,
    ) -> ChildRun:
        parent = (
            await session.execute(
                select(
                    Run.created_by_uuid,
                    Run.auth_uid,
                    Run.auth_subject,
                    Run.root_run_uuid,
                    Run.depth,
                    Run.locale,
                    Run.timezone,
                ).where(Run.run_uuid == parent_run_id)
            )
        ).one_or_none()
        return cls(
            parent_run_id=parent_run_id,
            root_run_id=(parent.root_run_uuid if parent else None) or parent_run_id,
            depth=(parent.depth if parent else 0) + 1,
            agent_version_id=agent_version_id,
            created_by=parent.created_by_uuid if parent else None,
            auth_uid=parent.auth_uid if parent else None,
            auth_subject=parent.auth_subject if parent else None,
            approval_mode=approval_mode,
            locale=parent.locale if parent else None,
            timezone=parent.timezone if parent else None,
        )


class SubAgentService:
    def __init__(
        self,
        sessionmaker: async_sessionmaker[AsyncSession],
        settings: Settings,
        dispatch: DispatchRun,
        relay: EventRelay,
        *,
        parent_run_id: UUID,
        parent_thread: Thread,
        parent_spec: AgentSpec,
        agent_version_id: UUID,
    ) -> None:
        self._sessionmaker = sessionmaker
        self._settings = settings
        self._dispatch = dispatch
        self._relay = relay
        self._parent_run_id = parent_run_id
        self._spec = parent_spec
        self._agent_version_id = agent_version_id
        self._claims = BatchClaims()
        self._admission = SubAgentAdmission(sessionmaker, settings, relay)
        self._threads = SubAgentThreads(sessionmaker, parent_thread, SkillSeeder(settings))

    async def spawn(
        self,
        name: str,
        task: str,
        *,
        fresh: bool = False,
        approval_mode: str | None = None,
    ) -> str:
        sub = self._spec.subagent(name)
        if sub is None:
            known = ", ".join(s.name for s in self._spec.subagents) or "（无）"
            msg = f"SubAgent {name!r} 不存在。可用的是：{known}"
            raise SubAgentRejected(msg)

        claimed = sub.session_mode == "persistent" and self._claims.claim(name)
        if not claimed:
            sub = replace(sub, session_mode="ephemeral")
        try:
            async with self._sessionmaker() as session:
                child = await ChildRun.of(
                    session,
                    self._parent_run_id,
                    agent_version_id=self._agent_version_id,
                    approval_mode=approval_mode,
                )
            await self._admission.check(child.root_run_id)
            return str(await self._start(sub, task, fresh=fresh, child=child))
        finally:
            if claimed:
                self._claims.release(name)

    async def _start(
        self, sub: SubAgentSpec, description: str, *, fresh: bool, child: ChildRun
    ) -> UUID:
        run_id = uuid4()
        async with self._admission.admit(child.root_run_id):
            thread_id = await self._threads.resolve(sub, fresh=fresh)
            try:
                await self._create_run(description, run_id=run_id, thread_id=thread_id, child=child)
            except ThreadLocked:
                spare = replace(sub, session_mode="ephemeral")
                thread_id = await self._threads.resolve(spare, fresh=True)
                await self._create_run(description, run_id=run_id, thread_id=thread_id, child=child)

        await self._dispatch(run_id)
        logger.info(
            "派出 SubAgent %s → 子会话 %s 子 run %s（父 run %s，深度 %d）",
            sub.name,
            thread_id,
            run_id,
            child.parent_run_id,
            child.depth,
        )
        return run_id

    async def _create_run(
        self,
        description: str,
        *,
        run_id: UUID,
        thread_id: UUID,
        child: ChildRun,
    ) -> None:
        async with self._sessionmaker() as session:
            runs = RunRepository(session)
            serial = ThreadSerial(runs, self._relay, lease_s=self._settings.run_lease_s)
            await serial.occupy(thread_id, owner=run_id)
            try:
                await runs.create(
                    run_id=run_id,
                    thread_id=thread_id,
                    agent_version_id=child.agent_version_id,
                    parent_run_id=child.parent_run_id,
                    root_run_id=child.root_run_id,
                    depth=child.depth,
                    created_by=child.created_by,
                    auth_uid=child.auth_uid,
                    auth_subject=child.auth_subject,
                    approval_mode=child.approval_mode,
                    locale=child.locale,
                    timezone=child.timezone,
                )
                await ThreadRepository(session).add_message(
                    thread_id=thread_id,
                    role="user",
                    content=[{"type": "text", "text": description}],
                    run_id=run_id,
                )
                await session.commit()
            except BaseException:
                await serial.release(thread_id, owner=run_id)
                raise


_PARTIAL_LIMIT = 4_000


class SubAgentResult:
    @classmethod
    async def of(cls, session: AsyncSession, tokens: Sequence[str]) -> dict[str, str]:
        if not tokens:
            return {}
        ids: dict[str, UUID] = {}
        out: dict[str, str] = {}
        for token in tokens:
            try:
                ids[token] = UUID(token)
            except ValueError:
                logger.warning("waiting_on 里的 sub_run_id 非法：%r", token)
                out[token] = "SubAgent 的子 run 记录无法解析，本轮拿不到它的结论。"
        runs = RunRepository(session)
        found = await runs.get_many(ids.values())
        threads = await ThreadRepository(session).by_ids(r.thread_uuid for r in found.values())
        outputs = await runs.run_outputs(
            r.run_uuid for r in found.values() if r.status in _TERMINAL
        )
        for token, run_id in ids.items():
            run = found.get(run_id)
            out[token] = (
                "SubAgent 的 run 记录丢失，没有拿到结论。"
                if run is None
                else cls._conclusion(run, threads.get(run.thread_uuid), outputs)
            )
        return out

    @classmethod
    def _conclusion(
        cls, run: Run, thread: Thread | None, outputs: Mapping[UUID, tuple[str, int]]
    ) -> str:
        name = (thread.subagent_name if thread is not None else None) or "SubAgent"
        if run.status not in _TERMINAL:
            return f"{name} 尚未结束（状态 {run.status}），本轮拿不到它的结论。"
        text, tool_calls = outputs.get(run.run_uuid, ("", 0))
        started, finished = run.started_at, run.finished_at
        return cls.text(
            name,
            status=run.status,
            error=run.error_message,
            text=text,
            tool_calls=tool_calls,
            tokens=int(run.total_tokens or 0),
            duration_s=(finished - started).total_seconds() if started and finished else None,
            persistent=thread is None or thread.status != "ephemeral",
        )

    @staticmethod
    def text(
        name: str,
        *,
        status: str,
        error: str | None,
        text: str,
        tool_calls: int,
        tokens: int,
        duration_s: float | None,
        persistent: bool,
    ) -> str:
        if status == "succeeded":
            body = text or (
                f"（{name} 完成了任务，但没有给出文字结论。这不等于「没有发现」："
                f"需要结论的话再派一次让它补上，或者自己核实。）"
            )
        else:
            detail = (error or "").strip()
            body = f"{name} 以 {status} 结束" + (f"：{detail}" if detail else "") + "。"
            if text:
                cut = len(text) > _PARTIAL_LIMIT
                clipped = text[:_PARTIAL_LIMIT] + ("\n…（已截断）" if cut else "")
                body += (
                    "\n\n它停下之前的最后一段输出（部分结果，可能不完整，使用前请核实）：\n"
                    + clipped
                )
            else:
                body += "\n\n它停下之前没有留下文字输出。"

        attrs = [
            f'subagent="{name}"',
            f'status="{status}"',
            f'session="{"persistent" if persistent else "ephemeral"}"',
            f'tokens="{tokens}"',
            f'tool_calls="{tool_calls}"',
        ]
        if duration_s is not None:
            attrs.append(f'duration_s="{round(duration_s)}"')
        return f"{body}\n\n<subagent {' '.join(attrs)}/>"
