from __future__ import annotations

import builtins
from collections.abc import Iterable, Sequence
from datetime import UTC, datetime, timedelta
from uuid import UUID

from atlas_base import uuid7
from atlas_engine.contracts.messages import KIND_CHAT, StoredMessage
from atlas_servicekit import affected
from sqlalchemy import Text, and_, cast, delete, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import Agent, Message, Run, Thread
from ..db.session import fetch_one
from ..domain.workspace_layout import DEFAULT_WORKSPACE_DIR


def _escape_like(text: str) -> str:
    """用户输入里的 % _ \\ 按字面找。"""
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


class ThreadRepository:
    """唯一接触 thread / message 表的地方。"""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    # ------------------------------------------------------------------ 读

    async def by_id(self, thread_id: UUID) -> Thread | None:
        """只要会话行本身，不 join agent。

        调用方（续跑时解析委派结论）要的只是 subagent_name —— 为它多 join
        一张表是白付一次连接开销。
        """
        return await fetch_one(self._session, Thread, Thread.thread_uuid == thread_id)

    async def by_ids(self, thread_ids: Iterable[UUID]) -> dict[UUID, Thread]:
        """同 by_id，一次取多个。"""
        ids = set(thread_ids)
        if not ids:
            return {}
        rows = await self._session.scalars(select(Thread).where(Thread.thread_uuid.in_(ids)))
        return {row.thread_uuid: row for row in rows}

    async def get(self, thread_id: UUID) -> tuple[Thread, Agent] | None:
        stmt = (
            select(Thread, Agent)
            .join(Agent, Agent.agent_uuid == Thread.agent_uuid)
            .where(Thread.thread_uuid == thread_id)
        )
        row = (await self._session.execute(stmt)).one_or_none()
        return (row[0], row[1]) if row else None

    async def list(
        self,
        *,
        owner: UUID | None = None,
        status: str | None = None,
        cursor: tuple[datetime, UUID] | None = None,
        limit: int = 30,
        q: str | None = None,
        origin: str | None = None,
    ) -> builtins.list[tuple[Thread, Agent]]:
        """q：按标题、智能体名、对话内容找（不受已加载条数限制）。
        origin：direct = 人直接建的；app = 业务应用（如 TeamFlow）建的；None = 都要。"""
        # ★ 只列用户会话。子会话是父会话的一部分（它的 message 是委派的
        #   中间过程），出现在会话列表里等于把内部过程当成用户的对话。
        stmt = (
            select(Thread, Agent)
            .join(Agent, Agent.agent_uuid == Thread.agent_uuid)
            .where(Thread.parent_thread_uuid.is_(None))
        )
        if owner is not None:  # 只列本主体的会话（权限设计 §7.4）
            stmt = stmt.where(Thread.created_by_uuid == owner)
        if origin == "direct":
            stmt = stmt.where(Thread.source_app.is_(None))
        elif origin == "app":
            stmt = stmt.where(Thread.source_app.is_not(None))
        if q and (kw := q.strip()):
            like = f"%{_escape_like(kw)}%"
            # 对话内容：只看对话轮（kind=chat），工具结果不算。消息体是 JSON 块，按文本找
            said = (
                select(Message.id)
                .where(
                    Message.thread_uuid == Thread.thread_uuid,
                    Message.kind == KIND_CHAT,
                    cast(Message.content, Text).ilike(like, escape="\\"),
                )
                .exists()
            )
            stmt = stmt.where(
                or_(
                    Thread.title.ilike(like, escape="\\"),
                    Agent.name.ilike(like, escape="\\"),
                    said,
                )
            )
        if status:
            stmt = stmt.where(Thread.status == status)
        else:
            # 调试预览的会话是编辑页的一部分，不算用户的对话
            stmt = stmt.where(Thread.status != "preview")
        if cursor is not None:
            ts, last_id = cursor
            # keyset：(updated_at, id) 严格小于游标
            stmt = stmt.where(
                or_(
                    Thread.updated_at < ts,
                    and_(Thread.updated_at == ts, Thread.thread_uuid < last_id),
                )
            )
        stmt = stmt.order_by(Thread.updated_at.desc(), Thread.thread_uuid.desc()).limit(limit)
        return [(r[0], r[1]) for r in (await self._session.execute(stmt)).all()]

    async def list_messages(
        self,
        thread_id: UUID,
        *,
        cursor: tuple[datetime, UUID] | None = None,
        limit: int = 50,
    ) -> builtins.list[Message]:
        """倒序：最新的在前，前端向上滚加载更旧的。

        ★ 只列 kind='chat'。工具结果（kind='tool_result'）是 role='user' 的
          消息，放进来前端会渲染成一串**空的用户气泡** —— 它的 content 里
          只有 tool_result block，而 MessageStream 的 blocksOf 只认 text。
          工具调用的展示本来就走事件流（Inspector 的「工具」页），不走这里。
        """
        stmt = select(Message).where(Message.thread_uuid == thread_id, Message.kind == KIND_CHAT)
        if cursor is not None:
            ts, last_id = cursor
            stmt = stmt.where(
                or_(
                    Message.created_at < ts,
                    and_(Message.created_at == ts, Message.message_uuid < last_id),
                )
            )
        stmt = stmt.order_by(Message.created_at.desc(), Message.message_uuid.desc()).limit(limit)
        return list((await self._session.execute(stmt)).scalars())

    async def using_workspace(
        self, owner: UUID, paths: builtins.list[str]
    ) -> builtins.list[tuple[Thread, bool]]:
        """这个人的会话里，工作目录是 paths 之一或在它们下面的根会话。

        → [(会话, 整棵树有没结束的 run)]

        工作空间里改名、删除目录前查它：工作目录建会话时定下、之后不变（沙箱里的 cwd）。空串 =
        整个工作空间。调试预览的会话（status=preview）不算：它们不出现在会话列表里。
        """
        from .run import _UNFINISHED

        if not paths:
            return []
        # 按文件主体：以数字员工为权限的会话的工作目录在数字员工的 files/ 下，不在这个人的
        scope = Thread.owner_uuid == owner
        if "" not in paths:
            scope = and_(
                scope,
                or_(
                    Thread.workspace_dir.in_(paths),
                    *(Thread.workspace_dir.startswith(f"{p}/", autoescape=True) for p in paths),
                ),
            )
        rows = (
            await self._session.execute(
                select(Thread.thread_uuid, Thread.root_thread_uuid).where(
                    scope, Thread.status != "preview"
                )
            )
        ).all()
        if not rows:
            return []
        busy_threads = set(
            (
                await self._session.execute(
                    select(Run.thread_uuid).where(
                        Run.thread_uuid.in_([r.thread_uuid for r in rows]),
                        Run.status.in_(_UNFINISHED),
                    )
                )
            ).scalars()
        )
        busy_roots = {
            r.root_thread_uuid or r.thread_uuid for r in rows if r.thread_uuid in busy_threads
        }
        roots = (
            await self._session.execute(
                select(Thread)
                .where(scope, Thread.status != "preview", Thread.parent_thread_uuid.is_(None))
                .order_by(Thread.updated_at.desc())
            )
        ).scalars()
        return [(t, t.thread_uuid in busy_roots) for t in roots]

    # ------------------------------------------------------------------ 写

    async def live_ids(self) -> builtins.list[UUID]:
        """沙箱回收眼里「还活着」的会话：没归档的，加上归档了但还有没结束的 run 的。

        ★ 归档的会话不算活：task 的 fresh=true 丢弃的子会话不会再被复用，它的沙箱（ACP Pod）
          不回收就一直占着配额。用户手动恢复归档会话时，下一轮重新建沙箱（CLI 从 /state resume）。
        """
        from .run import _UNFINISHED

        unfinished = select(Run.thread_uuid).where(Run.status.in_(_UNFINISHED))
        stmt = select(Thread.thread_uuid).where(
            or_(Thread.status != "archived", Thread.thread_uuid.in_(unfinished))
        )
        return list((await self._session.execute(stmt)).scalars())

    async def create(
        self,
        *,
        agent_id: UUID,
        title: str,
        created_by: UUID,
        parent_thread_id: UUID | None = None,
        subagent_name: str | None = None,
        status: str = "active",
        source_app: str | None = None,
        memory: str = "on",
        workspace_dir: str | None = None,
        owner: tuple[UUID, str] | None = None,
        app_workspace: UUID | None = None,
        platform_services: Sequence[str] = (),
    ) -> Thread:
        """workspace_dir：工作目录（相对文件主体的 files/，调用方已校验）。不给就是 workspace；
        子会话一律用父会话的（整棵会话树一个工作目录）。建会话时就落表，之后不变。

        owner：文件主体和种类（AuthSubjectPolicy 定的），不给 = 创建人、以人为权限；app_workspace：
        用的应用工作空间（调用方已校验能挂）。子会话这两样也照搬父会话的。

        platform_services：附带的平台服务，子会话没有（Thread.platform_services）。"""
        owner_uuid, owner_kind = owner or (created_by, "user")
        thread_uuid = uuid7()
        root_thread_id = None
        if parent_thread_id is not None:
            # ★ SubAgent 会话继承父会话的来源应用与记忆开关：父会话关了记忆，子会话不能偷偷开着。
            #   凭据跟着文件主体走（下面照搬的 owner），子会话和父会话拿到的一样。
            parent = (
                await self._session.execute(
                    select(
                        Thread.source_app,
                        Thread.memory,
                        Thread.root_thread_uuid,
                        Thread.workspace_dir,
                        Thread.owner_uuid,
                        Thread.owner_kind,
                        Thread.app_workspace_uuid,
                    ).where(Thread.thread_uuid == parent_thread_id)
                )
            ).one_or_none()
            # 会话树的根：父会话的根，父会话自己是根就是父会话（SubAgent 可以层层派下去）
            root_thread_id = parent_thread_id
            if parent is not None:
                source_app, memory = parent.source_app, parent.memory
                root_thread_id = parent.root_thread_uuid or parent_thread_id
                workspace_dir = parent.workspace_dir
                # 文件和沙箱跟着整棵会话树走：子会话的智能体是什么权限类型都一样
                owner_uuid, owner_kind = parent.owner_uuid, parent.owner_kind
                app_workspace = parent.app_workspace_uuid
        thread = Thread(
            thread_uuid=thread_uuid,
            agent_uuid=agent_id,
            title=title,
            # 用户建会话时给了标题就算 manual —— 自动生成永不覆盖（决策 5）
            title_source="manual" if title else "pending",
            status=status,
            created_by_uuid=created_by,
            parent_thread_uuid=parent_thread_id,
            root_thread_uuid=root_thread_id,
            subagent_name=subagent_name,
            source_app=source_app,
            memory=memory,
            workspace_dir=workspace_dir or DEFAULT_WORKSPACE_DIR,
            owner_uuid=owner_uuid,
            owner_kind=owner_kind,
            app_workspace_uuid=app_workspace,
            platform_services=list(platform_services) or None,
        )
        self._session.add(thread)
        await self._session.flush()
        # server_default 列（created_at / updated_at / latest_state ...）需显式 refresh，
        # 否则同步读取触发隐式 IO → MissingGreenlet
        await self._session.refresh(thread)
        return thread

    async def archive_of_agent(self, agent_id: UUID) -> int:
        """智能体归档了：它的会话保留、置为 archived（文档 §11.1）。返回几个。"""
        stmt = (
            update(Thread)
            .where(Thread.agent_uuid == agent_id, Thread.status != "archived")
            .values(status="archived")
        )
        return affected(await self._session.execute(stmt))

    # ------------------------------------------------------------------ 子会话

    async def find_subagent(self, parent_thread_id: UUID, name: str) -> Thread | None:
        """按 (父会话, 子智能体名) 找已有的子会话 —— 恢复的查找键。"""
        stmt = select(Thread).where(
            Thread.parent_thread_uuid == parent_thread_id,
            Thread.subagent_name == name,
            Thread.status == "active",
        )
        return (await self._session.execute(stmt)).scalars().one_or_none()

    async def archive_subagent(self, thread: Thread) -> None:
        """归档一个子会话，释放它占用的查找键。

        ★ 归档而不是删：历史不该因为一次 `fresh=True` 重来就消失（设计 §04）。
          `subagent_name` **保留** —— 它是执行器派生子智能体 spec 的依据，
          归档后的 run 仍要能回答「这是谁的会话」。释放查找键靠的是
          status：部分唯一索引与 find_subagent 都只认 active。
        """
        thread.status = "archived"
        await self._session.flush()

    async def count_subagent_threads(self, parent_thread_id: UUID) -> int:
        """父会话下的子会话数 —— 删除确认要显示它（设计 §12）。"""
        stmt = (
            select(func.count())
            .select_from(Thread)
            .where(Thread.parent_thread_uuid == parent_thread_id)
        )
        return int((await self._session.execute(stmt)).scalar_one())

    async def add_message(
        self,
        *,
        thread_id: UUID,
        role: str,
        content: builtins.list[dict],
        run_id: UUID | None = None,
        kind: str = KIND_CHAT,
    ) -> Message:
        message = Message(
            thread_uuid=thread_id, role=role, content=content, run_uuid=run_id, kind=kind
        )
        self._session.add(message)
        await self._session.flush()
        await self._session.refresh(message)
        return message

    async def add_messages(
        self,
        *,
        thread_id: UUID,
        messages: Sequence[StoredMessage],
        run_id: UUID | None = None,
    ) -> int:
        """批量写入一轮产出的完整消息序列。返回写入条数。

        ★ 时间戳**显式逐条递增**，不用列的 default。default 是
          `datetime.now(UTC)` 逐行求值，在快的机器上同一批里连续两次调用
          可以落在同一微秒 —— 而消息列表按 (created_at, id) 排序，并列时
          退化为按随机 UUID 排。后果是一条 assistant(tool_use) 可能排到它的
          tool_result 后面，下一轮重建历史时 provider 直接回 400
          （tool_result 找不到对应的 tool_use）。

          迁移 0003 已经为「同一事务内并列」改过一次时钟口径；那一次改的是
          **单条**插入，这里是同一批里的多条，要自己保证严格递增。
        """
        if not messages:
            return 0
        base = datetime.now(UTC)
        self._session.add_all(
            [
                Message(
                    thread_uuid=thread_id,
                    role=stored.role,
                    kind=stored.kind,
                    content=stored.content,
                    run_uuid=run_id,
                    created_at=base + timedelta(microseconds=index),
                )
                for index, stored in enumerate(messages)
            ]
        )
        await self._session.flush()
        return len(messages)

    async def set_generated_title(self, thread_id: UUID, *, title: str, degraded: bool) -> bool:
        """写入自动生成的标题（§8）。返回是否真的写入。

        ★ `title_source='manual'` 的一律跳过 —— 用户改过的标题被自动生成
          冲掉是很恼人的 bug，决策 5 里 title_source 这个字段就是为它存在的。
          条件写在 UPDATE 的 WHERE 里而不是先查后写：并发下先查后写会有窗口，
          用户恰好在这期间改名就被覆盖了。
        """
        stmt = (
            update(Thread)
            .where(Thread.thread_uuid == thread_id, Thread.title_source != "manual")
            .values(title=title, title_source="fallback" if degraded else "generated")
        )
        result = await self._session.execute(stmt)
        return bool(affected(result))

    async def set_placeholder_title(self, thread_id: UUID, *, title: str) -> bool:
        """还没有标题的会话先放一个临时标题（问题的开头），不改 title_source：
        仍是 pending，下一轮成功时照常生成正式标题。"""
        stmt = (
            update(Thread)
            .where(
                Thread.thread_uuid == thread_id,
                Thread.title_source == "pending",
                Thread.title == "",
            )
            .values(title=title)
        )
        result = await self._session.execute(stmt)
        return bool(affected(result))

    async def count_messages(self, thread_id: UUID) -> int:
        """★ 与 list_messages 同口径：只数对话轮。

        工具结果也数进去的话，会话列表上的「N 条消息」会随工具调用次数
        暴涨 —— 一轮里调十次工具就多二十条，而用户只发了一句话。
        """
        stmt = (
            select(func.count())
            .select_from(Message)
            .where(Message.thread_uuid == thread_id, Message.kind == KIND_CHAT)
        )
        return int((await self._session.execute(stmt)).scalar_one())

    async def tree_ids(self, thread: Thread) -> builtins.list[UUID]:
        """这个会话和它下面的全部子会话（SubAgent 可以继续派 SubAgent，子会话是一棵树）。"""
        ids = [thread.thread_uuid]
        frontier = [thread.thread_uuid]
        while frontier:
            frontier = list(
                await self._session.scalars(
                    select(Thread.thread_uuid).where(Thread.parent_thread_uuid.in_(frontier))
                )
            )
            ids.extend(frontier)
        return ids

    async def unfinished_runs(self, ids: Sequence[UUID]) -> builtins.list[tuple[UUID, str]]:
        """这些会话里还没结束的 run：(run_id, 状态)。"""
        rows = await self._session.execute(
            select(Run.run_uuid, Run.status).where(
                Run.thread_uuid.in_(ids), Run.status.in_(("queued", "running", "suspended"))
            )
        )
        return [(run_id, status) for run_id, status in rows]

    async def delete(self, thread: Thread) -> None:
        """会话是真删：连同整棵子会话树，以及挂在它们上面的全部行。

        ★ 迁移 0013 去掉了外键（引用完整性由代码保证），ON DELETE CASCADE 不复存在 ——
          只删 thread 行会留下大量孤儿行（残留的未结束 run 还会占用全局的子智能体名额）。
          新增挂在会话或 run 上的表，要在这里补上。
        ★ 子会话要整棵删：SubAgent 再派的 SubAgent 挂在它自己的会话下面，只删一层会留下孙辈。
        ★ 还有没结束的 run 时不能删（调用方先判，见 ThreadService.delete）：执行器的下一个检查点
          会把消息写回一个已经删掉的会话。
        与 agent 不同：会话没有"别的行还指着它"的问题。
        """
        from ..db.models import (
            Approval,
            CliSession,
            MemoryBackfill,
            Message,
            MessageFeedback,
            Run,
            RunEvent,
            RunState,
            SandboxExecution,
            ThreadContext,
            ThreadMemory,
        )

        ids = await self.tree_ids(thread)
        run_ids = select(Run.run_uuid).where(Run.thread_uuid.in_(ids)).scalar_subquery()
        for stmt in (
            delete(Approval).where(Approval.run_uuid.in_(run_ids)),
            delete(RunState).where(RunState.run_uuid.in_(run_ids)),
            delete(SandboxExecution).where(SandboxExecution.run_uuid.in_(run_ids)),
            delete(RunEvent).where(RunEvent.thread_uuid.in_(ids)),
            delete(MessageFeedback).where(MessageFeedback.thread_uuid.in_(ids)),
            delete(Message).where(Message.thread_uuid.in_(ids)),
            delete(Run).where(Run.thread_uuid.in_(ids)),
            delete(ThreadContext).where(ThreadContext.thread_uuid.in_(ids)),
            delete(CliSession).where(CliSession.thread_uuid.in_(ids)),
            delete(ThreadMemory).where(ThreadMemory.thread_uuid.in_(ids)),
            delete(MemoryBackfill).where(MemoryBackfill.thread_uuid.in_(ids)),
            delete(Thread).where(Thread.thread_uuid.in_(ids[1:])),
        ):
            await self._session.execute(stmt)
        await self._session.delete(thread)
        await self._session.flush()
