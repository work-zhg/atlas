from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from atlas_engine.contracts.spec import resolve_summarizer_model
from atlas_engine.runtime.context import ContextLimits, ContextPorts, ReminderSource
from atlas_engine.runtime.summarize import Summarizer
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from atlas_agent.executor.context import load_instructions
from atlas_agent.executor.segment_data import Segment

from ..domain.model_builder import ModelBuilder
from ..domain.workspace_layout import WorkspaceLayout
from ..repositories.model_catalog import ModelCatalogRepository
from ..services.compaction import make_failure_hook, make_persist_hook, thread_summarizer
from ..settings import Settings
from .run_models import models_of

if TYPE_CHECKING:
    from ..memory import MemoryTurn

logger = logging.getLogger(__name__)


@dataclass
class ContextContribution:
    instructions: Any
    memory_block: str | None
    ports: ContextPorts


class ContextManager:
    def __init__(
        self,
        sessionmaker: async_sessionmaker[AsyncSession],
        settings: Settings,
        model_builder: ModelBuilder,
    ) -> None:
        self._sessionmaker = sessionmaker
        self._settings = settings
        self._build_model = model_builder

    async def contribute(
        self,
        segment: Segment,
        *,
        workspace: Any,
        memory: MemoryTurn | None,
        reminders: Sequence[ReminderSource] = (),
        readable_store: Any = None,
    ) -> ContextContribution:
        sources: list[ReminderSource] = []
        if memory is not None:
            turn = memory
            sources.append(lambda _state: turn.reminders())
        sources.extend(reminders)
        return ContextContribution(
            instructions=await load_instructions(
                self._sessionmaker, workspace, segment.thread.created_by_uuid
            ),
            memory_block=memory.block if memory is not None else None,
            ports=ContextPorts(
                offload_store=readable_store,
                result_limit_tokens=self._settings.context_result_limit_tokens,
                batch_cap_tokens=self._settings.context_batch_cap_tokens,
                reminder_sources=sources,
                limits=await self._limits_for(segment, workspace=workspace),
                offload_dir=f"{_atlas_dir(segment)}/large_tool_results",
                input_dir=f"{_atlas_dir(segment)}/conversation_history",
            ),
        )

    async def _limits_for(self, segment: Segment, *, workspace: Any) -> ContextLimits | None:
        if not segment.spec.compaction.enabled:
            return None
        window, model_max_output, assumed = await self._limits(segment)
        cache_expired = segment.history_upto is not None and (
            (datetime.now(UTC) - segment.history_upto).total_seconds()
            >= self._settings.prompt_cache_ttl_s
        )
        return ContextLimits(
            window=window,
            model_max_output=model_max_output,
            summarizer=self._summarizer(segment),
            workspace=workspace,
            failure_count=segment.compaction_failures,
            on_failed=make_failure_hook(self._sessionmaker, segment.thread_id),
            on_compacted=make_persist_hook(self._sessionmaker, segment.thread_id),
            cache_expired=cache_expired,
            window_assumed=assumed,
        )

    async def _limits(self, segment: Segment) -> tuple[int, int, bool]:
        spec = segment.spec
        model = spec.model.model
        entry = models_of(segment).entry(model)
        if entry is not None and entry.max_input_tokens:
            return (
                entry.max_input_tokens,
                entry.max_output_tokens or spec.model.max_output_tokens,
                False,
            )
        async with self._sessionmaker() as session:
            limits = await ModelCatalogRepository(session).limits(model)
        if limits is not None:
            return (*limits, False)
        fallback = self._settings.context_window_fallback
        logger.warning("模型 %s 没登记上下文窗口，按 %d 兜底清理和压缩", model, fallback)
        return fallback, spec.model.max_output_tokens, True

    def _summarizer(self, segment: Segment) -> Summarizer:
        spec = segment.spec
        name = resolve_summarizer_model(spec.compaction.summarizer_model, spec.model.model)
        return thread_summarizer(
            self._build_model,
            name,
            endpoint=models_of(segment).endpoint,
            provider=spec.model.provider,
        )


def _atlas_dir(segment: Segment) -> str:
    t = segment.thread
    layout = WorkspaceLayout.of(t.owner_uuid, t.thread_uuid, t.workspace_dir, space=t.space_prefix)
    return layout.real(layout.atlas_dir)
