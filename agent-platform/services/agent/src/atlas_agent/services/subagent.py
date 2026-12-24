"""SubAgent 的 server 侧：把一次 `task` 调用变成 SubAgent 会话上的一个子 run，
以及把子 run 的结局整形成交给父模型的结论文本。

设计见 detail/subagent.html。三句话概括：

  · SubAgent 的会话是 **thread**，不是 run —— 查找键 (parent_thread_id, subagent_name)
  · 一次 `task` 是这个会话上的一个 **run**，parent_run_id 指回派出它的 run
  · 父 run **不等**：spawn 立刻返回子 run id，父 run 挂起；子 run 跑完叫醒它，
    续跑时把结论交回（contracts/suspension.py，与审批同一条路）

「父在等结论」是语义，不是进程状态：等的是一个**独立可寻址**的子 run —— 它有
自己的 run_id、自己的事件、自己的审批、自己的取消令牌，孤儿回收天然覆盖。
SubAgent 也能继续派 SubAgent，这条路一层层叠上去：孙 run 叫醒子 run，子 run
交出结论后再叫醒根 run。

★ engine 侧看到的只有 `SubAgentSpawner`（三个标量进、子 run id 出）。本模块是它唯一的
  实现，也是唯一知道「SubAgent 的会话是一行 thread」的地方。
"""

from __future__ import annotations

import contextlib
import logging
from collections.abc import AsyncIterator, Mapping, Sequence
from dataclasses import dataclass
from uuid import UUID, uuid4

from atlas_engine.contracts.spec import AgentSpec, SubAgentSpec
from atlas_redislock import LockError
from atlas_tenancy import TenantScope
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ..db.models import Run, Thread
from ..domain.run_executor import DispatchRun
from ..errors import ThreadLocked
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

#: 等准入锁的上限。锁只在「数一次 + 插一行」期间持有，正常几毫秒；等不到说明同一时刻派的太多
_ADMISSION_WAIT_S = 10.0


class SubAgentRejected(RuntimeError):
    """派不出去。消息是**给模型看的**，必须可操作。

    ★ 拒绝要在调用的那一刻发生，不能让模型等到锁超时才知道。撞上限、
      同轮同名、会话被占都归这里 —— kernel 的 SubAgentMiddleware 把它接成
      一条失败的工具结果，模型于是能改派、合并任务或自己动手。
    """


class BatchClaims:
    """这一批里正在派的持久子智能体名：同名的共用一个会话、必须串行。

    ★ 同轮同名在这里拒，而不是等它去撞会话串行锁。撞锁的表现是「卡住直到超时」，模型既不知道
      原因也拿不到替代方案。只对持有会话的（persistent）成立：一次性 SubAgent 每次新建会话，
      彼此不争锁 —— 「并行调研五个选项」正是它存在的理由（设计 §09）。
    """

    def __init__(self) -> None:
        self._inflight: set[str] = set()

    def claim(self, name: str) -> None:
        # ★ 检查与占位之间**一个 await 都不能有**（所以是同步方法）。模型在一批里发两个 task
        #   是并发执行的，中间让出一次，两者就都能通过检查。
        if name in self._inflight:
            msg = (
                f"{name} 已在这一批里被派出。它持有会话，同名的必须串行 —— "
                f"把两个子任务合并成一次，或改派给不同的 SubAgent。"
            )
            raise SubAgentRejected(msg)
        self._inflight.add(name)

    def release(self, name: str) -> None:
        self._inflight.discard(name)


class SubAgentAdmission:
    """两个上限：同时在跑的子 run 数，和这棵 run 树累计派出的子 run 数。"""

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
        """锁住再数，过了才进来；调用方在里面找 / 建子会话、建子 run。

        ★ 「数 → 建」在准入锁里做：先数再建、中间不锁的话，同一批并发派出的几个 SubAgent
          数到的都是派之前的数，会一起通过（软上限）。
        ★ 找 / 建子会话也在锁里、数过之后：放在前面的话，被拒时已经建好了一次性子会话（孤儿）、
          fresh=True 已经把旧的持久子会话归档了（下次「恢复」拿到的是空会话）。
          代价是新会话投技能也在锁里，同一租户并发派 SubAgent 时要多等一会儿
        """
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

        # ★ 按整棵树数（含 SubAgent 再派出去的）：层数不设上限，按父 run 数的话
        #   一条「A 派 A 再派 A……」的链永远撞不上限
        used = await runs.count_subruns_in_tree(root_run_id)
        if used >= self._settings.subagent_max_per_run:
            msg = (
                f"这一轮已派出 {used} 个 SubAgent（含它们再派出去的），达到上限 "
                f"{self._settings.subagent_max_per_run}。剩下的工作请自己完成，"
                f"或在下一轮里继续。"
            )
            raise SubAgentRejected(msg)


class SubAgentThreads:
    """找到或建出子智能体的会话，挂在派出它的那一层会话下面。"""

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
        """找到（或建出）这个 SubAgent 的会话。

        三条分支，差别只在「查不查已有子会话」：
          persistent + 未要求 fresh → 命中就复用，这就是「恢复」
          persistent + fresh        → 归档旧的、新建一个（历史不删）
          ephemeral                 → 永远新建，跑完归档 ⇒ 可以并行

        ★ 查找键的父会话是**派出它的那一层**：SubAgent 再派的 SubAgent 挂在它自己的
          会话下面，会话随 run 一起长成一棵树。
        """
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
                # 标题固定：子会话不进会话列表，标题只在父会话详情页的
                # 分支上出现 —— 让它在那里一眼可辨，不值得再烧一次模型调用。
                title=f"子智能体 · {sub.name}",
                created_by=self._created_by,
                parent_thread_id=self._parent_thread_id,
                subagent_name=sub.name,
                # ★ 一次性子会话从出生就是 'ephemeral'：它因此既不被
                #   find_subagent 命中（不会被「恢复」），也不占
                #   (parent, subagent_name) 的部分唯一索引 —— 于是同一个
                #   一次性 SubAgent 可以真并行。subagent_name 照常写入，
                #   执行器要靠它派生 SubAgent 的 spec。
                status="ephemeral" if sub.session_mode == "ephemeral" else "active",
            )
            # ★ 技能按**子会话自己的** thread_id 投送。它挂的 workspace 是
            #   根会话的，skills 却必须是自己的（设计 §03）。
            await self._seeder.seed(thread, sub.skills)
            await session.commit()
            return thread.thread_uuid


@dataclass(frozen=True)
class ChildRun:
    """子 run 从父 run 继承的东西。

    发起人 = 父 run 的发起人（权限设计 §11）；按谁判也沿用父 run：内联的 SubAgent 是父 Agent
    配置的一部分，没有自己的权限类型（数字员工设计 §5.2；跨 Agent 委派以后按目标 Agent 自己的
    类型重取）。审批模式取派活那一刻父 run 的，版本是父 run 的版本。
    """

    parent_run_id: UUID
    root_run_id: UUID
    depth: int
    agent_version_id: UUID
    created_by: UUID | None
    auth_uid: UUID | None
    auth_subject: str | None
    approval_mode: str | None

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
                ).where(Run.run_uuid == parent_run_id)
            )
        ).one_or_none()
        return cls(
            parent_run_id=parent_run_id,
            # run 树的根：父 run 的根；父 run 自己是根（用户输入的那个 run）就是它
            root_run_id=(parent.root_run_uuid if parent else None) or parent_run_id,
            depth=(parent.depth if parent else 0) + 1,
            agent_version_id=agent_version_id,
            created_by=parent.created_by_uuid if parent else None,
            auth_uid=parent.auth_uid if parent else None,
            auth_subject=parent.auth_subject if parent else None,
            approval_mode=approval_mode,
        )


class SubAgentService:
    """`SubAgentSpawner` 的实现：一个 run（一段）派 SubAgent 的入口。

    ★ 生命周期绑定**一段执行**，不是进程级单例：每段建图时新建一个，绑定正在跑的
      run（即子 run 的父 run）。`_claims` 记的是「这一批里已经在派谁」。
    """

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
        #: 起子 run：与用户发起的 run 同一条链路（Run 执行器的派发，在父 run 所在的实例上起）
        self._dispatch = dispatch
        self._relay = relay
        self._parent_run_id = parent_run_id
        self._spec = parent_spec
        self._agent_version_id = agent_version_id
        self._claims = BatchClaims()
        self._admission = SubAgentAdmission(sessionmaker, settings, relay)
        self._threads = SubAgentThreads(sessionmaker, parent_thread, SkillSeeder(settings))

    # ------------------------------------------------------------------ 入口

    async def spawn(
        self,
        name: str,
        task: str,
        *,
        fresh: bool = False,
        approval_mode: str | None = None,
    ) -> str:
        """`SubAgentSpawner` 的唯一实现：起一个子 run，立刻返回它的 id，不等它跑完。

        approval_mode 是派活那一刻父 run 的审批模式，记到子 run 上（设计 D6）：native 子 run
        直接沿用；acp 子 run 由 CliRuntime 与它自己的 permission_mode 取更严格的。

        签名与 `atlas_engine.contracts.SubAgentSpawner` 保持一字不差 ——
        runtime_checkable 只查方法存在，参数形状靠 tests/test_seam_contracts.py
        的真实调用钉住。
        """
        sub = self._spec.subagent(name)
        if sub is None:
            known = ", ".join(s.name for s in self._spec.subagents) or "（无）"
            msg = f"SubAgent {name!r} 不存在。可用的是：{known}"
            raise SubAgentRejected(msg)

        claimed = sub.session_mode == "persistent"
        if claimed:
            self._claims.claim(name)
        try:
            async with self._sessionmaker() as session:
                child = await ChildRun.of(
                    session,
                    self._parent_run_id,
                    agent_version_id=self._agent_version_id,
                    approval_mode=approval_mode,
                )
            # 先查一遍：多数拒绝在这里给出，不为一个派不出去的 SubAgent 排队等锁。
            # 算数的是准入锁里的那一次（admit）
            await self._admission.check(child.root_run_id)
            return str(await self._start(sub, task, fresh=fresh, child=child))
        finally:
            if claimed:
                self._claims.release(name)

    # ------------------------------------------------------------------ 起子 run

    async def _start(
        self, sub: SubAgentSpec, description: str, *, fresh: bool, child: ChildRun
    ) -> UUID:
        run_id = uuid4()
        async with self._admission.admit(child.root_run_id):
            thread_id = await self._threads.resolve(sub, fresh=fresh)
            await self._create_run(
                sub, description, run_id=run_id, thread_id=thread_id, child=child
            )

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
        sub: SubAgentSpec,
        description: str,
        *,
        run_id: UUID,
        thread_id: UUID,
        child: ChildRun,
    ) -> None:
        """准入锁里、数过之后：占子会话 → 建子 run 和它的任务书，一个事务提交。

        子会话也是 thread，会话串行原样适用 —— 同名 SubAgent 因此必然串行。
        """
        async with self._sessionmaker() as session:
            runs = RunRepository(session)
            serial = ThreadSerial(runs, self._relay, lease_s=self._settings.run_lease_s)
            try:
                await serial.occupy(thread_id, owner=run_id)
            except ThreadLocked as exc:
                msg = (
                    f"{sub.name} 的会话正被另一个 run 占用。它持有会话，同名的必须串行 —— "
                    f"稍后重试，或改派给别的 SubAgent。"
                )
                raise SubAgentRejected(msg) from exc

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
                )
                # 任务书就是子会话这一轮的输入（message 为事实源，执行器从表里重建）。
                # ★ 与子 run 同一个事务：分两次提交的话，第二次失败就留下一个没有输入的 run，
                #   兜底任务会把它领走、拿空输入跑一遍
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


#: 失败 / 被停止时附带的部分输出上限：它只是线索，不该比一次正常结论还长。
_PARTIAL_LIMIT = 4_000


class SubAgentResult:
    """子 run 的结局 → 交给父模型的 task 结果。"""

    @classmethod
    async def of(cls, session: AsyncSession, tokens: Sequence[str]) -> dict[str, str]:
        """子 run 的 id（waiting_on 里的 token）→ 它的结论，一次取完 —— 续跑时放进 decisions，由
        SubAgentMiddleware 填进 `task` 的结果。

        ★ 兜底两种不该发生但必须有交代的情形：记录丢了、以及子 run 居然还没
          跑完。后者说明 join barrier 漏了一个口子；返回一句实话比让那个调用
          继续悬空强 —— 图会再挂起一次，而关卡已经判它结清，于是死循环。
        """
        if not tokens:
            return {}
        ids: dict[str, UUID] = {}
        out: dict[str, str] = {}
        for token in tokens:
            try:
                ids[token] = UUID(token)
            except ValueError:  # 不该发生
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
        """子 run 的结局 → 交给父模型的 ToolMessage 文本（纯函数，便于单测）。

        ★ 三种情形都不能让父模型读成「没有发现」：
            成功有结论    结论原文
            成功没结论    明确说没给结论、这不等于没发现、怎么补救
            失败 / 停止   照实说状态和原因；有部分输出就附上并标明「可能不完整」
        ★ 末尾一行统计：父模型据此判断这次花了多少、值不值得再派；持久
          会话还提示它下次只需补充新信息（与工具描述的说法一致）。
        """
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
