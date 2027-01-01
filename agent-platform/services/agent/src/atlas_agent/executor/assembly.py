from __future__ import annotations

import dataclasses
import logging
from collections.abc import Awaitable, Callable
from datetime import datetime
from typing import TYPE_CHECKING, Any, Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from atlas_base import LOCALES
from atlas_engine.contracts.events import EventType
from atlas_engine.contracts.spec import resolve_summarizer_model
from atlas_engine.runtime.assemble import Capabilities
from atlas_engine.runtime.runner import Titler
from atlas_engine.runtime.tool_registry import MEMORY_TOOL
from atlas_engine.runtime.translator import extract_text
from atlas_redis import RedisClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from atlas_agent.errors import CapabilityUnavailable
from atlas_agent.executor.segment_data import Segment, attached_services
from atlas_agent.i18n import t
from atlas_agent.providers.knowledge import KnowledgeService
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
from ..domain.model_builder import ModelBuilder
from ..domain.run_executor import DispatchRun
from ..params import RuntimeConfig
from ..providers.filesystem import WorkspaceRouting, make_workspace
from ..services.model_access import ModelResolver
from ..services.title import TitleService
from ..settings import Settings
from ..stream.relay import EventRelay
from .collaboration import Collaboration
from .context_manager import ContextManager
from .run_models import RunModels, models_of
from .tool_surface import ToolSurface

if TYPE_CHECKING:
    from ..memory import MemoryRuntime, MemoryTurn

logger = logging.getLogger(__name__)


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
        notices: list[tuple[EventType, dict[str, Any]]] | None = None,
        closers: list[Callable[[], Awaitable[None]]] | None = None,
    ) -> tuple[Capabilities, Titler | None]:
        memory = await self._memory_turn(segment, run_id=run_id)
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
            relay=relay,
            sandbox=sandbox,
            workspace=workspace,
            memory=memory,
            notices=notices,
            closers=closers,
        )
        collaboration = self._collaboration.contribute(segment, run_id=run_id, relay=relay)
        context = await self._context.contribute(
            segment,
            workspace=workspace,
            memory=memory,
            reminders=tools.reminders,
            readable_store=tools.readable_store,
        )

        models = models_of(segment)
        endpoint = models.endpoint
        chat = self._build_model(
            segment.spec.model,
            base_url=endpoint.base_url,
            api_key=endpoint.api_key,
            headers=endpoint.headers,
        )
        caps = Capabilities(
            model=chat,
            vision_model=(
                chat
                if segment.spec.inspect_screenshot and models.sees_images(segment.spec.model.model)
                else None
            ),
            tools=tools.extra_tools,
            pool=segment.pool,
            filesystem=workspace,
            sandbox=tools.sandbox,
            skills=tools.skills,
            approvals=collaboration.approvals,
            judge=collaboration.judge,
            spawner=collaboration.spawner,
            context=context.ports,
            instructions=context.instructions,
            memory=context.memory_block,
            knowledge=segment.knowledge.catalog() if segment.knowledge else None,
            credentials=tools.credentials_hint,
            prompt_cache_ttl=await self._prompt_cache_ttl(segment),
            workdir=ws.layout().workdir,
            today=datetime.now(ZoneInfo(segment.timezone or self._settings.prompt_timezone)).date(),
            language=LOCALES[segment.locale],
            prior_tokens=segment.prior_tokens,
            redact=tools.redact,
        )
        return caps, self._titler(segment)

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
            resume=segment.resume,
            history_upto=segment.history_upto,
            occurred_at=segment.input_at,
            compact_count=segment.compact_count,
        )

    async def with_models(self, segment: Segment) -> Segment:
        spec = segment.spec
        needed = [spec.model.model]
        if spec.compaction.enabled:
            cfg = spec.compaction
            needed.append(resolve_summarizer_model(cfg.summarizer_model, spec.model.model))
        resolver = ModelResolver(self._settings)
        key, gateway = await resolver.resolve(segment.thread.agent_uuid, spec.name, needed)
        main = resolver.via_gateway(spec.model)
        entry = key.get(main.model)
        if entry is not None and entry.max_output_tokens:
            main = dataclasses.replace(
                main, max_output_tokens=min(main.max_output_tokens, entry.max_output_tokens)
            )
        if entry is not None:
            kept = {k: v for k, v in main.params.items() if k in entry.param_keys}
            if dropped := sorted(set(main.params) - set(kept)):
                logger.info("模型 %s 没登记参数 %s，这次不传", main.model, "、".join(dropped))
            main = dataclasses.replace(main, params=kept)
        spec = dataclasses.replace(
            spec,
            model=main,
            subagents=tuple(
                dataclasses.replace(sub, model=resolver.via_gateway(sub.model))
                for sub in spec.subagents
            ),
        )
        endpoint = gateway.for_session(segment.thread_id)
        models = RunModels(endpoint, {m.name: m for m in key.models})
        return dataclasses.replace(segment, spec=spec, models=models)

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
                owner=thread.created_by_uuid,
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
                model_asker(self._settings, self._build_model, spec.model, models_of(segment)),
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
            used=recently_used(segment.history),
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
        if resolution.turn is None:
            return segment
        return dataclasses.replace(segment, knowledge=resolution.turn)

    def _titler(self, segment: Segment) -> Titler | None:
        thread = segment.thread
        if thread.title_source != "pending":
            return None

        question = extract_text(segment.question)
        service = TitleService(self._settings, self._build_model)

        async def titler(answer: str) -> dict[str, Any] | None:
            return await service.generate(question, answer)

        return titler

    async def _prompt_cache_ttl(self, segment: Segment) -> Literal["5m", "1h"] | None:
        if not segment.spec.model.prompt_cache:
            return None
        return self._settings.prompt_cache_ttl


def _refresher(settings: Settings, thread: Any) -> Callable[[], Awaitable[None]]:
    async def close() -> None:
        refresh_in_background(settings, thread)

    return close
