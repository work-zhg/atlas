from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from atlas_engine.contracts.spec import resolve_summarizer_model
from atlas_engine.runtime import ContextPorts, ReminderSource, Summarizer
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ..providers.llm.model_builder import ModelBuilder
from ..services.condensing import history_dirs, summarizer
from ..services.model_access import ResolvedModel
from ..settings import Settings
from .context import load_instructions
from .run_models import models_of
from .segment_data import Segment

if TYPE_CHECKING:
    from ..memory import MemoryTurn
    from ..services.model_window import ModelWindow

__all__ = ["ContextContribution", "ContextManager"]


@dataclass
class ContextContribution:
    instructions: str | None
    memory: str | None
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
        readable_store: Any,
        memory: MemoryTurn | None,
        window: ModelWindow,
    ) -> ContextContribution:
        settings = self._settings
        reminders: list[ReminderSource] = []
        if memory is not None:
            remembered = memory
            reminders.append(lambda _turn: remembered.reminders())
        return ContextContribution(
            instructions=await load_instructions(
                self._sessionmaker, workspace, segment.thread.created_by_uuid
            ),
            memory=(memory.block or None) if memory is not None else None,
            ports=ContextPorts(
                store=readable_store,
                workspace=workspace,
                summarize=self._summarizer(segment),
                result_limit_tokens=settings.context_result_limit_tokens,
                batch_limit_tokens=settings.context_batch_cap_tokens,
                input_limit_tokens=settings.context_batch_cap_tokens,
                reminders=reminders,
                refresh_memory=memory.refresh if memory is not None else None,
                cache_expired=self._idle(segment),
                window_assumed=window.assumed,
                **history_dirs(segment.thread),
            ),
        )

    def _idle(self, segment: Segment) -> bool:
        if segment.history_upto is None:
            return False
        idle_s = (datetime.now(UTC) - segment.history_upto).total_seconds()
        return idle_s >= self._settings.prompt_cache_ttl_s

    def _summarizer(self, segment: Segment) -> Summarizer | None:
        spec = segment.spec
        if not spec.compaction.enabled:
            return None
        models = models_of(segment)
        name = resolve_summarizer_model(spec.compaction.summarizer_model, spec.model.model)
        return summarizer(self._build_model, ResolvedModel(models.require(name), models.endpoint))
