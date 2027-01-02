from __future__ import annotations

import dataclasses
import logging
from collections.abc import Awaitable, Callable
from datetime import datetime
from typing import TYPE_CHECKING, Any
from uuid import UUID
from zoneinfo import ZoneInfo

from atlas_base import LOCALES
from atlas_engine.contracts.events import EventType
from atlas_engine.contracts.spec import resolve_summarizer_model
from atlas_engine.runtime import Capabilities
from atlas_engine.runtime.tool_registry import MEMORY_TOOL
from atlas_redis import RedisClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from atlas_agent.errors import CapabilityUnavailable
from atlas_agent.executor.segment_data import Segment, attached_services
from atlas_agent.i18n import t
from atlas_agent.providers.knowledge import KnowledgeService, TurnKnowledge
from atlas_agent.providers.mcp import McpToolset
from atlas_agent.sandbox.component import SandboxComponent
from atlas_agent.sandbox.native import WorkspaceRef

from ..browser.component import BrowserComponent, refresh_in_background
from ..browser.login import BrowserNotConfigured
from ..browser.plan import BrowserPlan
from ..capability import (
    CandidateScope,
    CandidateSource,
    CapabilitySelector,
    LoadedSet,
    PoolLimits,
    SegmentPool,
    SkillShelf,
    model_asker,
    recently_used,
)
from ..domain.run_executor import DispatchRun
from ..memory.runtime import MEMORY_WRITES
from ..params import RuntimeConfig
from ..providers.filesystem import WorkspaceRouting, make_workspace
from ..providers.llm.model_builder import ModelBuilder
from ..services.model_access import ModelResolver, ResolvedModel
from ..services.model_window import ModelWindow
from ..settings import Settings
from ..stream.relay import EventRelay
from .collaboration import Collaboration
from .context_manager import ContextManager
from .run_models import RunModels, models_of
from .tool_surface import ToolSurface

if TYPE_CHECKING:
    from atlas_engine.contracts.model import Model

    from ..memory import MemoryRuntime, MemoryTurn
    from ..memory.runtime import Reopening

logger = logging.getLogger(__name__)

_CHECK_TOKENS = 1_024


@dataclasses.dataclass(frozen=True)
class Assembled:
    capabilities: Capabilities
    version: str


class MemoryNotConfigured(CapabilityUnavailable):
    pass


class CapabilityAssembly:
    def __init__(
        self,
        sessionmaker: async_sessionmaker[AsyncSession],
        settings: Settings,
        model_builder: ModelBuilder,
        dispatch_run: DispatchRun | None = None,
        memory: MemoryRuntime | None = None,
    ) -> None:
        self._sessionmaker = sessionmaker
        self._settings = settings
        self._build_model = model_builder
        self._memory = memory
        self._tools = ToolSurface(settings, sessionmaker)
        self._collaboration = Collaboration(sessionmaker, settings, model_builder, dispatch_run)
        self._context = ContextManager(sessionmaker, settings, model_builder)

    async def capabilities(
        self,
        segment: Segment,
        *,
        run_id: UUID,
        redis: RedisClient,
        relay: EventRelay,
        yielding: Callable[[], bool],
        notices: list[tuple[EventType, dict[str, Any]]] | None = None,
        closers: list[Callable[[], Awaitable[None]]] | None = None,
    ) -> Assembled:
        memory = await self._memory_turn(segment, run_id=run_id)
        if memory is not None and not memory.available and notices is not None:
            notices.append((EventType.MEMORY_SKIPPED, {"message": t("memory.skippedTurn")}))
        sandbox = (
            SandboxComponent.build(self._settings, redis)
            if self._settings.sandbox_enabled
            else None
        )
        thread = segment.thread
        browser = BrowserComponent.attach(self._settings, sandbox) if sandbox else None
        if browser is not None and segment.spec.sandbox.browser and closers is not None:
            closers.append(_refresher(self._settings, thread))
        ws = WorkspaceRef.of_thread(thread)
        selectable = segment.pool.skills if segment.pool is not None else ()
        workspace = make_workspace(
            self._settings,
            thread.owner_uuid,
            segment.thread_id,
            thread.workspace_dir,
            skills=[(s.slug, s.version) for s in (*segment.spec.skills, *selectable)],
            routing=WorkspaceRouting(sandbox.native, sandbox.exec, ws) if sandbox else None,
            space=thread.space_prefix,
        )

        tools = await self._tools.contribute(
            segment,
            run_id=run_id,
            redis=redis,
            sandbox=sandbox,
            workspace=workspace,
            memory=memory,
            notices=notices,
            closers=closers,
        )
        collaboration = self._collaboration.contribute(segment, run_id=run_id, relay=relay)
        models = models_of(segment)
        entry = models.require(segment.spec.model.model)
        async with self._sessionmaker() as session:
            window = await ModelWindow.of(
                session, entry, fallback=self._settings.context_window_fallback
            )
        context = await self._context.contribute(
            segment,
            workspace=workspace,
            readable_store=tools.readable_store,
            memory=memory,
            window=window,
        )
        model = self._build_model(segment.spec.model, entry, models.endpoint, window=window.tokens)
        caps = Capabilities(
            model=model,
            vision_model=model
            if segment.spec.inspect_screenshot and entry.supports_vision
            else None,
            checker=await self._checker(segment),
            tools=tools.extra_tools,
            pool=segment.pool,
            filesystem=workspace,
            sandbox=tools.sandbox,
            skills=tools.skills,
            loadable=selectable,
            approvals=collaboration.approvals,
            judge=collaboration.judge,
            spawner=collaboration.spawner,
            context=context.ports,
            instructions=context.instructions,
            memory=context.memory,
            knowledge=segment.knowledge.catalog() if segment.knowledge else None,
            credentials=tools.credentials_hint,
            workdir=ws.layout().workdir,
            today=datetime.now(ZoneInfo(segment.timezone or self._settings.prompt_timezone)).date(),
            language=LOCALES[segment.locale],
            redact=tools.redact,
            yielding=yielding,
        )
        epoch = memory.epoch if memory is not None else 0
        return Assembled(caps, f"{segment.agent_version_id}:{epoch}")

    async def _checker(self, segment: Segment) -> Model | None:
        if not segment.spec.completion:
            return None
        try:
            found = await ModelResolver(self._settings).for_purpose("completion_check")
        except Exception:
            logger.warning("取不到做完成检查的模型，用智能体自己的", exc_info=True)
            found = None
        if found is None:
            models = models_of(segment)
            found = ResolvedModel(models.require(segment.spec.model.model), models.endpoint)
        return found.open(self._build_model, max_output=_CHECK_TOKENS, params={"thinking": "off"})

    async def _memory_turn(self, segment: Segment, *, run_id: UUID) -> MemoryTurn | None:
        wants_write = MEMORY_TOOL in segment.spec.tool_names
        if wants_write and self._memory is None and segment.thread.memory != "off":
            raise MemoryNotConfigured(t("memory.selectedNotConnected"))
        if self._memory is None:
            return None
        return await self._memory.turn(
            segment.thread,
            run_id=run_id,
            writable=wants_write,
            occurred_at=segment.input_at,
            reopening=_reopening(segment),
            writes=sum(
                1
                for record in segment.calls
                if record.settled and record.call.name in MEMORY_WRITES
            ),
        )

    async def with_models(self, segment: Segment) -> Segment:
        spec = segment.spec
        needed = [spec.model.model]
        if spec.compaction.enabled:
            cfg = spec.compaction
            needed.append(resolve_summarizer_model(cfg.summarizer_model, spec.model.model))
        key, gateway = await ModelResolver(self._settings).resolve(
            segment.thread.agent_uuid, spec.name, needed
        )
        models = RunModels(
            gateway.for_session(segment.thread_id), {model.name: model for model in key.models}
        )
        entry = models.require(spec.model.model)
        params = entry.known(spec.model.params)
        if dropped := sorted(set(spec.model.params) - set(params)):
            logger.info(
                "模型 %s 没登记这些参数或取值，这次不传：%s", entry.name, "、".join(dropped)
            )
        most = spec.model.max_output_tokens
        main = dataclasses.replace(
            spec.model, params=params, max_output_tokens=min(most, entry.max_output_tokens or most)
        )
        return dataclasses.replace(
            segment, spec=dataclasses.replace(spec, model=main), models=models
        )

    async def with_platform_services(
        self,
        segment: Segment,
        *,
        redis: RedisClient,
        notices: list[tuple[EventType, dict[str, Any]]] | None = None,
    ) -> Segment:
        services = attached_services(segment, self._settings.skill_platform_services)
        spec, skipped = await McpToolset(self._settings, redis).attach(
            segment.spec, services, agent_id=segment.thread.agent_uuid
        )
        if notices is not None:
            notices.extend(skipped)
        return dataclasses.replace(segment, spec=spec)

    async def with_pool(self, segment: Segment, *, redis: RedisClient) -> Segment:
        if not segment.spec.auto_select:
            return segment
        try:
            pool = await self._pool(segment, redis)
        except Exception:
            logger.exception("准备可选的技能和工具失败，这一轮只用选好的")
            return segment
        if pool is None:
            return segment
        names = tuple(dict.fromkeys((*segment.spec.tool_names, *pool.tool_ids)))
        spec = dataclasses.replace(segment.spec, tool_names=names)
        return dataclasses.replace(segment, spec=spec, pool=pool)

    async def _pool(self, segment: Segment, redis: RedisClient) -> SegmentPool | None:
        spec, thread = segment.spec, segment.thread
        config = await RuntimeConfig(self._settings, self._sessionmaker).browser_config()
        browser = (config.skill, config.computer_use_skill)
        workspace = make_workspace(
            self._settings,
            thread.owner_uuid,
            segment.thread_id,
            thread.workspace_dir,
            space=thread.space_prefix,
        )
        loaded = LoadedSet.parse(segment.loaded)
        candidates = await CandidateSource(self._settings, redis).collect(
            CandidateScope(
                agent_id=thread.agent_uuid,
                agent_name=spec.name,
                tool_names=spec.tool_names,
                skills=tuple(s.slug for s in spec.skills),
                hidden_skills=frozenset(s.slug for s in browser if s is not None),
                has_workspace=workspace is not None,
            ),
            loaded,
        )
        if not candidates.size and loaded.empty:
            return None
        if workspace is not None:
            workspace.gate.admit((s.slug, s.version) for s in candidates.skills)
        pool = SegmentPool(
            candidates,
            loaded,
            selector=CapabilitySelector(
                model_asker(
                    self._settings, self._build_model, spec.model.model, models_of(segment)
                ),
                timeout_s=self._settings.select_timeout_s,
                agent_name=spec.name,
                agent_about=spec.description,
            ),
            shelf=SkillShelf(self._settings, workspace),
            limits=PoolLimits(
                over_skills=self._settings.select_over_skills,
                over_tools=self._settings.select_over_tools,
                over_tokens=self._settings.select_over_tokens,
            ),
            used=recently_used(segment.entries),
        )
        await pool.restore()
        return pool

    async def with_browser(self, segment: Segment) -> Segment:
        spec = segment.spec
        if not spec.browser:
            return segment
        if not self._settings.sandbox_enabled:
            raise BrowserNotConfigured(t("browser.sandboxOff"))
        config = await RuntimeConfig(self._settings, self._sessionmaker).browser_config()
        plan = BrowserPlan.of(spec, config)
        if plan is None:
            return segment
        vision = await ModelResolver(self._settings).sees_images(spec.model.model)
        spec = dataclasses.replace(
            spec,
            sandbox=plan.sandbox(spec.sandbox),
            skills=plan.skills(spec.skills, vision=vision),
        )
        return dataclasses.replace(segment, spec=spec)

    async def with_knowledge(
        self,
        segment: Segment,
        *,
        run_id: UUID,
        notices: list[tuple[EventType, dict[str, Any]]] | None = None,
    ) -> Segment:
        resolution = await KnowledgeService(self._settings).resolve(segment.spec.knowledge)
        if notices is not None:
            notices.extend(resolution.notices())
        known = resolution.turn
        if known is None and resolution.unavailable:
            known = TurnKnowledge((), looked_up=False)
        return dataclasses.replace(segment, knowledge=known)


def _reopening(segment: Segment) -> Reopening | None:
    saved = segment.opening
    if saved is None:
        return "compaction"
    entry = models_of(segment).require(segment.spec.model.model)
    same = (saved.model, saved.protocol) == (entry.name, entry.protocol)
    if same and saved.version.startswith(f"{segment.agent_version_id}:"):
        return None
    return "reopened"


def _refresher(settings: Settings, thread: Any) -> Callable[[], Awaitable[None]]:
    async def close() -> None:
        refresh_in_background(settings, thread)

    return close
