from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any
from uuid import UUID

from atlas_base import InvalidCursor, decode_cursor, encode_cursor, said
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..app_workspaces import AppWorkspaces
from ..auth.agent_access import AgentAccess
from ..auth.principal import Principal
from ..auth.subject import AuthSubjectPolicy
from ..auth.uc import UCClient
from ..browser.component import BrowserComponent
from ..db.models import Agent, AgentVersion, Device, ScheduledTask, Thread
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
from ..i18n import t
from ..redisx import shared_redis
from ..repositories.agent import AgentRepository
from ..repositories.device import DeviceRepository
from ..repositories.ledger import LedgerRepository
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
    ThreadTaskOut,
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
    skills: Sequence[str] = (),
    acts_as: UUID | None = None,
    compact_count: int = 0,
    device: ThreadDeviceOut | None = None,
    scheduled_task: ThreadTaskOut | None = None,
) -> ThreadOut:
    return ThreadOut(
        id=thread.thread_uuid,
        agent_id=agent.agent_uuid,
        agent_slug=agent.slug,
        agent_name=agent.name,
        agent_avatar_key=agent.avatar_key,
        agent_status=agent.status,  # type: ignore[arg-type]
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
        skills=list(skills),
        acts_as=acts_as,
        source_app=thread.source_app,
        workspace_dir=thread.workspace_dir,
        device=device,
        scheduled_task=scheduled_task,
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
    if spec is None or spec.kind != "native":
        return None
    approval = spec.approval.to_engine()
    return ThreadApprovalOut(
        mode=approval.resolve(thread.approval_mode),
        default_mode=approval.default_mode,
        allowed_modes=list(approval.allowed_modes),
    )


def _model_choice_of(thread: Thread, spec: AgentSpecIn | None) -> ThreadModelOut | None:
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
        raise BadCursor(said(exc)) from exc


def _parse_position(cursor: str | None) -> int | None:
    if cursor is None:
        return None
    if not (cursor.isascii() and cursor.isdigit()):
        raise BadCursor(f"游标格式不合法: {cursor!r}")
    return int(cursor)


logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class TaskOrigin:
    task_uuid: UUID | None
    trial: bool = False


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
        self._memory = memory
        self._repo = ThreadRepository(session)
        self._agents = AgentRepository(session)
        self._access = AgentAccess(uc)

    async def on_agent_archived(self, event: AgentArchived) -> int:
        return await self._repo.archive_of_agent(event.agent_uuid)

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
        spec = await self._current_spec(agent)
        return _to_out(
            thread,
            agent,
            subagent_thread_count=await self._repo.count_subagent_threads(thread_id),
            active_run_id=await RunRepository(self._session).active_run_of(thread_id),
            last_run=(await RunRepository(self._session).latest_runs_of([thread_id])).get(
                thread_id
            ),
            approval=_approval_of(thread, spec),
            model_choice=_model_choice_of(thread, spec),
            skills=[skill.slug for skill in spec.skills] if spec is not None else (),
            acts_as=agent.digital_employee_uid if agent.acts_as_itself else None,
            compact_count=await self._compact_count(thread_id),
            device=await self._device_status(thread),
            scheduled_task=await self._task_of(thread),
        )

    async def _task_of(self, thread: Thread) -> ThreadTaskOut | None:
        if thread.scheduled_task_uuid is None:
            return None
        name = await self._session.scalar(
            select(ScheduledTask.name).where(ScheduledTask.task_uuid == thread.scheduled_task_uuid)
        )
        return ThreadTaskOut(id=thread.scheduled_task_uuid, name=name)

    async def _device_status(self, thread: Thread) -> ThreadDeviceOut | None:
        if thread.device_uuid is None:
            return None
        device = await DeviceRepository(self._session).get(thread.device_uuid)
        gateway = DeviceGateway(self._settings)
        status: DeviceState = "unknown"
        if device is not None and device.status == "active" and gateway.configured:
            try:
                online = await gateway.online(thread.device_uuid)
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
        rows = await LedgerRepository(self._session).page(
            thread_id, before=_parse_position(cursor), limit=limit + 1
        )
        has_more = len(rows) > limit
        rows = rows[:limit]
        return MessageListOut(
            data=TranscriptView.fold(rows),
            next_cursor=str(rows[-1].seq) if has_more and rows else None,
        )

    async def create(
        self,
        payload: ThreadCreate,
        *,
        principal: Principal | None = None,
        user_id: UUID | None = None,
        preview: bool = False,
        origin: TaskOrigin | None = None,
    ) -> ThreadOut:
        if principal is None:
            if user_id is None:
                raise TypeError("需要 principal 或 user_id")
            principal = Principal(uid=user_id)
        found = await self._agents.get(payload.agent_id)
        if found is None:
            raise NotFound(
                t("agent.missing", agent_id=payload.agent_id),
                agent_id=str(payload.agent_id),
            )
        agent, version = found
        await self._access.require(principal, agent)
        self._access.require_open(agent)
        user_id = principal.uid
        memory = payload.memory or ("off" if principal.app else "on")
        owner = AuthSubjectPolicy.workspace_owner(agent, user_id)
        if payload.platform_services and principal.app is None:
            raise BadRequest(t("chat.platformServices"))
        app_workspace = None
        if payload.app_workspace is not None:
            if payload.workspace_dir is not None:
                raise BadRequest(t("chat.oneWorkspace"))
            space = await AppWorkspaces(self._session, self._settings).attach(
                payload.app_workspace, app=principal.app, agent=agent
            )
            app_workspace = space.space_uuid
        workspace_dir = None
        if payload.workspace_dir is not None:
            try:
                workspace_dir = normalize_workspace_dir(payload.workspace_dir)
            except InvalidWorkspaceDir as exc:
                raise BadRequest(said(exc), workspace_dir=payload.workspace_dir) from exc
        thread = await self._repo.create(
            agent_id=agent.agent_uuid,
            title=payload.title,
            created_by=user_id,
            source_app=principal.app,
            memory=memory,
            status="preview" if preview or (origin is not None and origin.trial) else "active",
            workspace_dir=workspace_dir,
            owner=owner,
            app_workspace=app_workspace,
            platform_services=list(dict.fromkeys(payload.platform_services)),
            scheduled_task=origin.task_uuid if origin is not None else None,
        )
        on_device = await self._place_on_device(
            thread, self._spec_of(agent, version, preview=preview), payload, preview=preview
        )
        await self._session.refresh(thread)
        if not on_device:
            spec = AgentSpecIn.model_validate(version.spec)
            await SkillSeeder(self._settings).seed(thread, [r.to_engine() for r in spec.skills])
        if memory == "on" and self._memory is not None:
            await self._memory.register_thread(thread.thread_uuid, user_id)
        return _to_out(thread, agent, device=await self._device_status(thread))

    @staticmethod
    def _spec_of(agent: Agent, version: AgentVersion, *, preview: bool) -> AgentSpecIn:
        raw = agent.draft_spec if preview and agent.draft_spec is not None else version.spec
        return AgentSpecIn.model_validate(raw)

    async def _place_on_device(
        self, thread: Thread, spec: AgentSpecIn, payload: ThreadCreate, *, preview: bool
    ) -> bool:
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
        thread, _ = await self._require(thread_id)
        unfinished = await self._repo.unfinished_runs(await self._repo.tree_ids(thread))
        if any(status != "suspended" for _, status in unfinished) or (unfinished and not cancel):
            raise Conflict(t("chat.stopFirst"), thread_id=str(thread_id))
        for run_id, _ in unfinished:  # 逐个：每个 run 各自锁行、各自收尾
            assert cancel is not None
            await cancel(run_id)
        await self._repo.delete(thread)
        if thread.device_uuid is not None:
            devices = DeviceSessions(get_sessionmaker(), DeviceGateway(self._settings))
            await devices.release(thread.thread_uuid)
        sandbox = SandboxComponent.build(self._settings, shared_redis())
        BrowserComponent.attach(self._settings, sandbox)
        await sandbox.pods.release(thread.thread_uuid, thread.owner_uuid)
        if self._settings.sandbox_enabled and thread.sandbox_thread_id == thread.thread_uuid:
            await sandbox.native.release(WorkspaceRef.of_thread(thread))

    async def _require(self, thread_id: UUID) -> tuple[Thread, Agent]:
        found = await self._repo.get(thread_id)
        if found is None:
            raise NotFound(t("chat.missingId", thread_id=thread_id), thread_id=str(thread_id))
        return found
