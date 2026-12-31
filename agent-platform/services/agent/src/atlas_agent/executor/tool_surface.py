from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any
from uuid import UUID

from atlas_engine.contracts.events import EventType
from atlas_engine.contracts.tool_names import CHART_TOOL
from atlas_engine.contracts.tools import ToolSpec
from atlas_engine.runtime.tool_registry import BASH_TOOL, FILESYSTEM_TOOL, TOOL_REGISTRY
from atlas_engine.runtime.tools import estimate_tokens
from atlas_redis import RedisClient

from atlas_agent.credentials.delivery import CredentialDelivery, TurnCredentials
from atlas_agent.credentials.repo import make_client
from atlas_agent.errors import CapabilityUnavailable
from atlas_agent.executor.segment_data import Segment
from atlas_agent.i18n import t
from atlas_agent.sandbox.component import SandboxComponent
from atlas_agent.sandbox.exec import PollingPolicy, ShellSandbox
from atlas_agent.sandbox.native import WorkspaceRef, credential_proxy

from ..browser.host import session_env
from ..charts import ChartContext, ChartTool
from ..providers.filesystem.skill_copy import (
    SkillResolver,
    seed_session_skills,
    skill_dir,
    skill_refs_for,
)
from ..sandbox.base.execution.values import agent_env
from ..schedules.tools import ScheduleTools
from ..settings import Settings
from ..skills import skill_directory
from ..stream.relay import EventRelay, RedisCancelToken
from .tool_catalog import ToolCatalog

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

    from ..memory import MemoryTurn

logger = logging.getLogger(__name__)


class SandboxNotEnabled(CapabilityUnavailable):
    pass


@dataclass
class ToolContribution:
    extra_tools: list[ToolSpec] = field(default_factory=list)
    deferred_tools: list[ToolSpec] = field(default_factory=list)
    sandbox: Any = None
    skills: list[Any] = field(default_factory=list)
    reminders: list[Any] = field(default_factory=list)
    readable_store: Any = None
    redact: Callable[[str], str] | None = None
    credentials_hint: str | None = None


class ToolSurface:
    def __init__(
        self, settings: Settings, sessions: async_sessionmaker[AsyncSession] | None = None
    ) -> None:
        self._settings = settings
        self._credentials = (
            CredentialDelivery(sessions, git=make_client(settings))
            if sessions is not None
            else None
        )
        self._charts = ChartTool()
        self._schedules = ScheduleTools(sessions, settings) if sessions is not None else None
        self._catalog = ToolCatalog(settings)

    async def contribute(
        self,
        segment: Segment,
        *,
        run_id: UUID,
        redis: RedisClient,
        relay: EventRelay,
        sandbox: SandboxComponent | None,
        workspace: Any,
        memory: MemoryTurn | None,
        notices: list[tuple[EventType, dict[str, Any]]] | None = None,
        closers: list[Callable[[], Awaitable[None]]] | None = None,
    ) -> ToolContribution:
        external = await self._catalog.for_segment(segment, run_id=run_id, redis=redis)
        if notices is not None:
            notices.extend(external.notices)
        if closers is not None:
            closers.extend(external.closers)
        extra_tools = external.mcp
        deferred = _deferred_mcp_tools(extra_tools, self._settings)

        if memory is not None:
            extra_tools = [*extra_tools, *memory.tools()]

        extra_tools = [*extra_tools, *external.knowledge]

        if CHART_TOOL in segment.spec.tool_names:
            ctx = ChartContext(thread_id=segment.thread_id, run_id=run_id, files=workspace)
            extra_tools = [*extra_tools, self._charts.for_segment(ctx)]

        if self._schedules is not None:
            extra_tools = [*extra_tools, *await self._schedules.for_segment(segment)]

        shell = None
        secrets: TurnCredentials | None = None
        hint: str | None = None
        if BASH_TOOL in segment.spec.tool_names:
            if sandbox is None:
                raise SandboxNotEnabled(t("sandbox.shellNeedsSandbox"))
            settings = self._settings
            proxy = credential_proxy(segment.spec.sandbox)
            if self._credentials is not None and proxy:
                secrets = await self._credentials.for_turn(segment.thread)
                hint = secrets.hint(masked=True)
            shell = ShellSandbox(
                native=sandbox.native,
                exec=sandbox.exec,
                ledger=sandbox.ledger,
                ws=WorkspaceRef.of_thread(segment.thread),
                run_id=run_id,
                spec=segment.spec.sandbox,
                env={
                    **agent_env(segment.spec.name, segment.thread.thread_uuid, segment.locale),
                    **(session_env(segment.thread) if segment.spec.sandbox.browser else {}),
                },
                cancel=RedisCancelToken(relay, run_id),
                polling=PollingPolicy(settings.sandbox_poll_min_s, settings.sandbox_poll_max_s),
                output_limit=settings.sandbox_output_limit_bytes,
                idle_s=settings.cli_tool_idle_timeout_s,
                stall_cpu_pct=settings.sandbox_stall_cpu_pct,
                credentials=secrets,
                egress=sandbox.egress if proxy else None,
            )

        skill_metas, skipped = await SkillResolver(skill_directory(self._settings)).resolve(
            segment.spec.skills
        )
        # 逐个：下架的技能一般没有或就一两个；沙箱里删目录没有批量接口
        for item in skipped:
            if notices is not None:
                notices.append((EventType.SKILL_SKIPPED, item))
            if workspace is not None:
                await workspace.adelete(skill_dir(item["slug"], item["version"]), recursive=True)

        skills = (
            await seed_session_skills(workspace, skill_metas)
            if workspace is not None
            else skill_refs_for(skill_metas)
        )
        return ToolContribution(
            extra_tools=extra_tools,
            deferred_tools=deferred,
            sandbox=shell,
            skills=skills,
            reminders=TOOL_REGISTRY.reminders(set(segment.spec.tool_names)),
            readable_store=workspace if FILESYSTEM_TOOL in segment.spec.tool_names else None,
            redact=secrets.redactor() if secrets is not None else None,
            credentials_hint=hint,
        )


def _deferred_mcp_tools(tools: list[ToolSpec], settings: Settings) -> list[ToolSpec]:
    if not tools:
        return []
    size = sum(estimate_tokens(t) for t in tools)
    if len(tools) > settings.deferred_tools_min_count or size > settings.deferred_tools_min_tokens:
        return list(tools)
    return []
