from __future__ import annotations

from collections.abc import Awaitable, Callable, Iterable, Sequence
from dataclasses import dataclass, field
from typing import Any

from atlas_engine.contracts.spec import AgentSpec
from atlas_engine.kernel.context import (
    DEFAULT_CLEARABLE_TOOLS,
    CallRecovery,
    Compactor,
    ContextBudget,
    ContextMiddleware,
    ImageLimit,
    Reminders,
    ReminderSource,
    ResultClearing,
    ResultOffloader,
)
from atlas_engine.kernel.context.offload import INPUT_DIR, OFFLOAD_DIR

__all__ = ["ContextLimits", "ContextPorts", "ReminderSource", "context_pipeline"]

_REMINDER_BUDGET_WITHOUT_WINDOW = 4_000

_KEEP_IMAGES = 0


@dataclass(frozen=True)
class ContextLimits:
    window: int
    model_max_output: int
    summarizer: Any
    workspace: Any = None
    failure_count: int = 0
    on_failed: Callable[[int], Awaitable[None]] | None = None
    on_compacted: Callable[[dict[str, Any]], Awaitable[None]] | None = None
    cache_expired: bool = False
    window_assumed: bool = False


@dataclass(frozen=True)
class ContextPorts:
    offload_store: Any
    result_limit_tokens: int
    batch_cap_tokens: int
    reminder_sources: Sequence[ReminderSource] = field(default_factory=tuple)
    limits: ContextLimits | None = None
    offload_dir: str = OFFLOAD_DIR
    input_dir: str = INPUT_DIR


def context_pipeline(
    spec: AgentSpec, ports: ContextPorts, *, regenerable: Iterable[str] = ()
) -> ContextMiddleware:
    offloader = ResultOffloader(
        store=ports.offload_store,
        single_limit_tokens=ports.result_limit_tokens,
        batch_cap_tokens=ports.batch_cap_tokens,
        offload_dir=ports.offload_dir,
        input_dir=ports.input_dir,
    )
    sources = list(ports.reminder_sources)
    limits = ports.limits
    if limits is None:
        return ContextMiddleware(
            offloader=offloader,
            reminders=Reminders(budget_tokens=_REMINDER_BUDGET_WITHOUT_WINDOW, sources=sources),
            images=ImageLimit(keep=_KEEP_IMAGES),
        )
    cfg = spec.compaction
    budget = ContextBudget(
        context_window=limits.window,
        max_output_tokens=min(spec.model.max_output_tokens, limits.model_max_output),
        compact_ratio=cfg.trigger_ratio,
        clear_ratio=cfg.clear_ratio,
        warn_ratio=cfg.warn_ratio,
        window_assumed=limits.window_assumed,
    )
    compactor = Compactor(
        summarizer=limits.summarizer,
        keep_recent_turns=cfg.keep_recent_turns,
        workspace=limits.workspace,
        restore_files=cfg.restore_files,
        failure_count=limits.failure_count,
        on_failed=limits.on_failed,
        on_compacted=limits.on_compacted,
        offload_dir=ports.offload_dir,
    )
    return ContextMiddleware(
        offloader=offloader,
        reminders=Reminders(
            budget_tokens=int(budget.effective * cfg.attachment_budget_ratio), sources=sources
        ),
        budget=budget,
        clearing=ResultClearing(
            keep_recent=cfg.keep_recent_tool_results,
            clearable=DEFAULT_CLEARABLE_TOOLS | frozenset(regenerable),
            cache_expired=limits.cache_expired,
        ),
        compactor=compactor,
        recovery=CallRecovery(compactor=compactor, max_output_cap=limits.model_max_output),
        images=ImageLimit(keep=_KEEP_IMAGES),
    )
