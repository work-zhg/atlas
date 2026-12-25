"""会话与消息服务（文档 §11.2）。"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING, Any
from uuid import UUID

from atlas_base import InvalidCursor, decode_cursor, encode_cursor
from sqlalchemy.ext.asyncio import AsyncSession

from ..app_workspaces import AppWorkspaces
from ..auth.agent_access import AgentAccess
from ..auth.principal import Principal
from ..auth.subject import AuthSubjectPolicy
from ..auth.uc import UCClient
from ..browser.component import BrowserComponent
from ..db.models import Agent, AgentVersion, Device, Thread
from ..db.session import fetch_one, get_sessionmaker
from ..device.gateway import DeviceGateway, GatewayUnavailable
from ..device.sessions import DeviceSessions, PlacementPolicy
from ..domain.workspace_layout import InvalidWorkspaceDir, normalize_workspace_dir
from ..errors import (
    BadCursor,
    BadRequest,
    Conflict,
    NotFound,
)
from ..redisx import shared_redis
from ..repositories.agent import AgentRepository
from ..repositories.device import DeviceRepository
from ..repositories.run import RunRepository
from ..repositories.thread import ThreadRepository
from ..repositories.thread_context import ThreadContextRepository
from ..sandbox.component import SandboxComponent
from ..sandbox.native import WorkspaceRef
from ..schemas.agent import AgentSpecIn
from ..schemas.device import DeviceState, ThreadDeviceOut
from ..schemas.thread import (
    MessageListOut,
    ThreadApprovalOut,
    ThreadCreate,
    ThreadListOut,
    ThreadModelOut,
    ThreadOut,
    ThreadRunState,
    ThreadUpdate,
)
from ..settings import Settings
from .agent_events import AgentArchived
from .skill_seeder import SkillSeeder
from .transcript import TranscriptView

if TYPE_CHECKING:
    from ..memory import MemoryRuntime


def _to_out(
    thread: Thread,
    agent: Agent,
    *,
    subagent_thread_count: int = 0,
    active_run_id: UUID | None = None,
    last_run: dict[str, Any] | None = None,
    approval: ThreadApprovalOut | None = None,
    model_choice: ThreadModelOut | None = None,
    compact_count: int = 0,
    device: ThreadDeviceOut | None = None,
) -> ThreadOut:
    return ThreadOut(
        id=thread.thread_uuid,
        agent_id=agent.agent_uuid,
        agent_slug=agent.slug,
        agent_name=agent.name,
        agent_avatar_key=agent.avatar_key,
        title=thread.title,
        title_source=thread.title_source,
        status=thread.status,  # type: ignore[arg-type]
        parent_thread_id=thread.parent_thread_uuid,
        subagent_name=thread.subagent_name,
        memory=thread.memory,
        approval_mode=thread.approval_mode,
        approval=approval,
        model=thread.model,
        model_choice=model_choice,
        source_app=thread.source_app,
        workspace_dir=thread.workspace_dir,
        device=device,
        subagent_thread_count=subagent_thread_count,
        active_run_id=active_run_id,
        last_run=ThreadRunState(**last_run) if last_run is not None else None,
        message_count=thread.message_count,
        compact_count=compact_count,
        latest_state=thread.latest_state,
        created_at=thread.created_at,
        updated_at=thread.updated_at,
    )


def _device_of(
    thread: Thread, device: Device | None, status: DeviceState = "unknown"
) -> ThreadDeviceOut | None:
    """本机 CLI 会话跑在哪（对话头部的「设备名 · 本机路径」）。"""
    if thread.device_uuid is None or not thread.device_project_dir:
        return None
    if device is not None and device.status != "active":
        status = "revoked"
    return ThreadDeviceOut(
        id=thread.device_uuid,
        name=device.name if device is not None else "",
        project_dir=thread.device_project_dir,
        status=status,
    )


def _approval_of(thread: Thread, spec: AgentSpecIn | None) -> ThreadApprovalOut | None:
    """会话当前的审批模式与可选范围（CLI 智能体没有：权限由 CLI 管）。"""
    if spec is None or spec.kind != "native":
        return None
    approval = spec.approval.to_engine()
    return ThreadApprovalOut(
        mode=approval.resolve(thread.approval_mode),
        default_mode=approval.default_mode,
        allowed_modes=list(approval.allowed_modes),
    )


def _model_choice_of(thread: Thread, spec: AgentSpecIn | None) -> ThreadModelOut | None:
    """会话的主模型（与 executor/segment.py 换模型同一套规则）。

    子会话不给：SubAgent 用自己配置的模型。
    """
    if spec is None or thread.subagent_name:
        return None
    switchable = spec.kind == "native"
    return ThreadModelOut(
        model=(thread.model if switchable else None) or spec.model.model,
        default_model=spec.model.model,
        switchable=switchable,
    )


def _parse_cursor(cursor: str | None):
    if cursor is None:
        return None
    try:
        return decode_cursor(cursor)
    except InvalidCursor as exc:
        raise BadCursor(str(exc)) from exc


logger = logging.getLogger(__name__)


class ThreadService:
    def __init__(
        self,
        session: AsyncSession,
        settings: Settings,
        uc: UCClient | None = None,
        memory: MemoryRuntime | None = None,
    ) -> None:
        self._session = session
        self._settings = settings
        #: 记忆（doc/memory-design.html）。None = 没接入记忆服务
        self._memory = memory
        self._repo = ThreadRepository(session)
        self._agents = AgentRepository(session)
        #: 谁能用这个 Agent（AtlasAgent 数据权限）。没接用户中心时不限制
        self._access = AgentAccess(uc)

    async def on_agent_archived(self, event: AgentArchived) -> int:
        """订阅智能体的归档事件：它的会话一起归档。"""
        return await self._repo.archive_of_agent(event.agent_uuid)

    # ------------------------------------------------------------------ 读

    async def list(
        self,
        *,
        owner: UUID | None,
        status: str | None,
        cursor: str | None,
        limit: int,
        q: str | None = None,
        origin: str | None = None,
    ) -> ThreadListOut:
        rows = await self._repo.list(
            owner=owner,
            status=status,
            cursor=_parse_cursor(cursor),
            limit=limit + 1,
            q=q,
            origin=origin,
        )
        has_more = len(rows) > limit
        rows = rows[:limit]
        next_cursor = (
            encode_cursor(rows[-1][0].updated_at, rows[-1][0].thread_uuid)
            if has_more and rows
            else None
        )
        ids = [t.thread_uuid for t, _ in rows]
        runs = await RunRepository(self._session).latest_runs_of(ids)
        compacted = await ThreadContextRepository(self._session).compact_counts(ids)
        devices = await DeviceRepository(self._session).many(
            {t.device_uuid for t, _ in rows if t.device_uuid is not None}
        )
        return ThreadListOut(
            data=[
                _to_out(
                    t,
                    a,
                    last_run=runs.get(t.thread_uuid),
                    compact_count=compacted.get(t.thread_uuid, 0),
                    device=_device_of(t, devices.get(t.device_uuid) if t.device_uuid else None),
                )
                for t, a in rows
            ],
            next_cursor=next_cursor,
        )

    async def get(self, thread_id: UUID) -> ThreadOut:
        thread, agent = await self._require(thread_id)
        # 输入框旁的审批模式、模型选择器按智能体当前版本渲染
        spec = await self._current_spec(agent)
        # 只在详情上算：删除确认要显示会被一起删掉的子会话数（设计 §12）。
        return _to_out(
            thread,
            agent,
            subagent_thread_count=await self._repo.count_subagent_threads(thread_id),
            # 刷新后恢复事件流的入口（列表接口不算，避免 N+1）
            active_run_id=await RunRepository(self._session).active_run_of(thread_id),
            last_run=(await RunRepository(self._session).latest_runs_of([thread_id])).get(
                thread_id
            ),
            approval=_approval_of(thread, spec),
            model_choice=_model_choice_of(thread, spec),
            compact_count=await self._compact_count(thread_id),
            device=await self._device_status(thread),
        )

    async def _device_status(self, thread: Thread) -> ThreadDeviceOut | None:
        """本机 CLI 会话：设备名、目录和在线状态（设备网关不可用时说不清，给 unknown）。"""
        if thread.device_uuid is None:
            return None
        device = await DeviceRepository(self._session).get(thread.device_uuid)
        gateway = DeviceGateway(self._settings)
        status: DeviceState = "unknown"
        if device is not None and device.status == "active" and gateway.configured:
            try:
                online = await gateway.presence(str(thread.device_uuid)) is not None
                status = "online" if online else "offline"
            except GatewayUnavailable as exc:
                logger.warning(
                    "查设备在线状态时设备网关不可用（会话 %s）：%s", thread.thread_uuid, exc
                )
        return _device_of(thread, device, status)

    async def _compact_count(self, thread_id: UUID) -> int:
        counts = await ThreadContextRepository(self._session).compact_counts([thread_id])
        return counts.get(thread_id, 0)

    async def _current_spec(self, agent: Agent) -> AgentSpecIn | None:
        """智能体**当前版本**的配置（下一条消息就用它）。"""
        if agent.current_version_uuid is None:
            return None
        version = await fetch_one(
            self._session,
            AgentVersion,
            AgentVersion.agent_version_uuid == agent.current_version_uuid,
        )
        return AgentSpecIn.model_validate(version.spec) if version is not None else None

    async def list_messages(
        self, thread_id: UUID, *, cursor: str | None, limit: int
    ) -> MessageListOut:
        await self._require(thread_id)
        rows = await self._repo.list_messages(
            thread_id, cursor=_parse_cursor(cursor), limit=limit + 1
        )
        has_more = len(rows) > limit
        rows = rows[:limit]
        next_cursor = (
            encode_cursor(rows[-1].created_at, rows[-1].message_uuid) if has_more and rows else None
        )
        return MessageListOut(data=TranscriptView.fold(rows), next_cursor=next_cursor)

    # ------------------------------------------------------------------ 写

    async def create(
        self,
        payload: ThreadCreate,
        *,
        principal: Principal | None = None,
        user_id: UUID | None = None,
        preview: bool = False,
    ) -> ThreadOut:
        """principal 来自接口层；只给 user_id 的调用方（脚本、测试）按人直接操作处理。

        preview = 智能体编辑页的调试预览：不进会话列表，每一轮按草稿运行（见 create_run）。
        """
        if principal is None:
            if user_id is None:
                raise TypeError("需要 principal 或 user_id")
            principal = Principal(uid=user_id)
        found = await self._agents.get(payload.agent_id)
        if found is None:
            raise NotFound(f"智能体 {payload.agent_id} 不存在", agent_id=str(payload.agent_id))
        agent, version = found
        # 能用 = 看得到（已启用 READ、草稿 WRITE 试跑）；看不到的与不存在一样 404（权限设计 §7.5）
        await self._access.require(principal, agent)
        user_id = principal.uid
        # 业务应用（TeamFlow、评测…）建的会话默认关闭用户记忆：节点会话不是人的私人对话。
        # 调用方可以显式指定（评测的跨会话记忆用例要打开）
        memory = payload.memory or ("off" if principal.app else "on")
        # 文件主体：以人为权限是创建人，以数字员工为权限是数字员工（建时定、不改）
        owner = AuthSubjectPolicy.workspace_owner(agent, user_id)
        # 附带的平台服务：业务应用给自己的会话带上自己的工具。人直接建的会话要用什么在智能体上配
        if payload.platform_services and principal.app is None:
            raise BadRequest("platform_services 只有业务应用建会话时能给")
        # 应用工作空间：只有登记它的应用能指定、只给以数字员工为权限的智能体
        app_workspace = None
        if payload.app_workspace is not None:
            if payload.workspace_dir is not None:
                raise BadRequest("workspace_dir 和 app_workspace 只能给一个")
            space = await AppWorkspaces(self._session, self._settings).attach(
                payload.app_workspace, app=principal.app, agent=agent
            )
            app_workspace = space.space_uuid
        # 工作目录：指定了就校验（不能是根目录、隐藏目录、不能越界），不指定由仓储填
        # workspace。建会话时就落表，之后不变（沙箱里命令和 CLI 的 cwd）
        workspace_dir = None
        if payload.workspace_dir is not None:
            try:
                workspace_dir = normalize_workspace_dir(payload.workspace_dir)
            except InvalidWorkspaceDir as exc:
                raise BadRequest(str(exc), workspace_dir=payload.workspace_dir) from exc
        thread = await self._repo.create(
            agent_id=agent.agent_uuid,
            title=payload.title,
            created_by=user_id,
            source_app=principal.app,
            memory=memory,
            status="preview" if preview else "active",
            workspace_dir=workspace_dir,
            owner=owner,
            app_workspace=app_workspace,
            platform_services=list(dict.fromkeys(payload.platform_services)),
        )
        on_device = await self._place_on_device(
            thread, self._spec_of(agent, version, preview=preview), payload, preview=preview
        )
        await self._session.refresh(thread)
        if not on_device:
            # 本机 CLI 不投送技能：CLI 用电脑上本人的配置（本机 CLI 方案 §1.3）
            spec = AgentSpecIn.model_validate(version.spec)
            await SkillSeeder(self._settings).seed(thread, [r.to_engine() for r in spec.skills])
        if memory == "on" and self._memory is not None:
            # 建会话时登记本会话用到的记忆实例（§4.1）。失败不阻塞会话：本会话暂时不用记忆，
            # 下一个 Run 开始时再登记
            await self._memory.register_thread(thread.thread_uuid, user_id)
        return _to_out(thread, agent, device=await self._device_status(thread))

    @staticmethod
    def _spec_of(agent: Agent, version: AgentVersion, *, preview: bool) -> AgentSpecIn:
        """建会话按哪份配置定运行位置：调试预览按草稿（每一轮也按草稿跑），其余按当前版本。"""
        raw = agent.draft_spec if preview and agent.draft_spec is not None else version.spec
        return AgentSpecIn.model_validate(raw)

    async def _place_on_device(
        self, thread: Thread, spec: AgentSpecIn, payload: ThreadCreate, *, preview: bool
    ) -> bool:
        """本机 CLI：定下跑在哪台电脑、哪个目录（之后不变）。返回是不是本机 CLI 会话。

        直接新建用用户选的（不选就是默认设备、「默认项目地址 / 会话 id」）；调试预览只能是编辑者的
        默认设备（§2.7）。没有可用的电脑当场报错，不建出一个跑不起来的会话。
        """
        cli = spec.cli
        if spec.kind != "cli" or cli is None or cli.placement != "device":
            return False
        placement = await PlacementPolicy(DeviceRepository(self._session)).choose(
            thread.created_by_uuid,
            cli.to_engine(),
            root_thread=thread.thread_uuid,
            device=None if preview else payload.device_id,
            project_dir=None if preview else payload.project_dir,
        )
        thread.place_on(placement.device_uuid, placement.project_dir)
        await self._session.flush()
        return True

    async def update(self, thread_id: UUID, payload: ThreadUpdate) -> ThreadOut:
        thread, agent = await self._require(thread_id)
        if payload.title is not None:
            thread.rename(payload.title)
        if payload.status is not None:
            thread.status = payload.status
        await self._session.flush()
        await self._session.refresh(thread)
        return _to_out(thread, agent)

    async def delete(
        self, thread_id: UUID, *, cancel: Callable[[UUID], Awaitable[None]] | None = None
    ) -> None:
        """删会话（连同整棵子会话树）。cancel：执行器的取消，用来收掉挂起中的 run。

        ★ 还有 run 在排队或在跑时不删（409）：执行器的下一个检查点会把消息写回已删掉的会话，
          留下孤儿行。挂起中的 run 没有进程在跑（在等审批、等回答），当场取消收尾后再删。
        """
        thread, _ = await self._require(thread_id)
        unfinished = await self._repo.unfinished_runs(await self._repo.tree_ids(thread))
        if any(status != "suspended" for _, status in unfinished) or (unfinished and not cancel):
            raise Conflict("会话里还有一轮在执行，先停止再删除", thread_id=str(thread_id))
        for run_id, _ in unfinished:  # 逐个：每个 run 各自锁行、各自收尾
            assert cancel is not None
            await cancel(run_id)
        await self._repo.delete(thread)
        if thread.device_uuid is not None:
            # 本机 CLI：作废会话令牌（尽力而为，登记会自己过期）
            devices = DeviceSessions(get_sessionmaker(), DeviceGateway(self._settings))
            await devices.release(thread.thread_uuid)
        # 沙箱级联：经沙箱组件释放这个会话的业务（会话 Pod、工作区沙箱），失败不挡住会话删除
        #   （只记日志），残留由维护者的孤儿回收兜底
        sandbox = SandboxComponent.build(self._settings, shared_redis())
        # 浏览器的附加件：沙箱因此退役时先导出登录态
        BrowserComponent.attach(self._settings, sandbox)
        await sandbox.pods.release(thread.thread_uuid, thread.owner_uuid)
        if self._settings.sandbox_enabled and thread.sandbox_thread_id == thread.thread_uuid:
            # 原生沙箱按会话树的根绑定：删的是根会话时它才有沙箱
            await sandbox.native.release(WorkspaceRef.of_thread(thread))

    # ------------------------------------------------------------------ 沙箱

    # ------------------------------------------------------------------ 内部

    async def _require(self, thread_id: UUID) -> tuple[Thread, Agent]:
        found = await self._repo.get(thread_id)
        if found is None:
            raise NotFound(f"会话 {thread_id} 不存在", thread_id=str(thread_id))
        return found
