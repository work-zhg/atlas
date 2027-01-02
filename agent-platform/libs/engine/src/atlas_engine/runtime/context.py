from __future__ import annotations

from collections.abc import Awaitable, Callable, Iterable, Sequence
from dataclasses import dataclass, replace

from atlas_engine.contracts.filesystem import FilesystemProtocol
from atlas_engine.contracts.ledger import Entry, Opening
from atlas_engine.contracts.model import ModelTraits
from atlas_engine.contracts.spec import AgentSpec
from atlas_engine.kernel.context import (
    DEFAULT_CLEARABLE_TOOLS,
    INPUT_DIR,
    OFFLOAD_DIR,
    Compactor,
    ContextBudget,
    ResultClearing,
    ResultOffloader,
    SummaryWriter,
)
from atlas_engine.kernel.context.compactor import Compacted
from atlas_engine.kernel.gates.context import ContextGate
from atlas_engine.kernel.ledger import LedgerView
from atlas_engine.kernel.measure import estimate_entries
from atlas_engine.kernel.opening import ReminderSource

__all__ = ["ContextPorts", "ReminderSource", "compact_ledger", "context_gate"]

_KEPT_WHEN_ASKED = 1


@dataclass(frozen=True)
class ContextPorts:
    store: FilesystemProtocol | None = None
    workspace: FilesystemProtocol | None = None
    summarize: SummaryWriter | None = None
    result_limit_tokens: int = 32_000
    batch_limit_tokens: int = 80_000
    input_limit_tokens: int = 80_000
    offload_dir: str = OFFLOAD_DIR
    input_dir: str = INPUT_DIR
    reminders: Sequence[ReminderSource] = ()
    refresh_memory: Callable[[], Awaitable[str | None]] | None = None
    cache_expired: bool = False
    window_assumed: bool = False

    def offloader(self) -> ResultOffloader:
        return ResultOffloader(
            self.store,
            single_limit=self.result_limit_tokens,
            batch_limit=self.batch_limit_tokens,
            input_limit=self.input_limit_tokens,
            offload_dir=self.offload_dir,
            input_dir=self.input_dir,
        )


def context_gate(
    spec: AgentSpec,
    ports: ContextPorts,
    traits: ModelTraits,
    *,
    regenerable: Iterable[str] = (),
    reopen: Callable[[], Awaitable[Opening]] | None = None,
) -> ContextGate:
    offloader = ports.offloader()
    if not traits.context_window:
        return ContextGate(offloader)
    cfg = spec.compaction
    budget = _budget(spec, ports, traits)
    return ContextGate(
        offloader,
        reopen=reopen,
        budget=budget,
        clearing=ResultClearing(
            keep_recent=cfg.keep_recent_tool_results,
            clearable=DEFAULT_CLEARABLE_TOOLS | frozenset(regenerable),
        ),
        compactor=compactor(spec, ports, budget, offloader),
        cache_expired=ports.cache_expired,
    )


def _budget(spec: AgentSpec, ports: ContextPorts, traits: ModelTraits) -> ContextBudget:
    cfg = spec.compaction
    return ContextBudget(
        window=traits.context_window,
        clear_ratio=cfg.clear_ratio,
        compact_ratio=cfg.trigger_ratio,
        target_ratio=cfg.target_ratio,
        max_output=min(spec.model.max_output_tokens, traits.max_output or traits.context_window),
        assumed=ports.window_assumed,
    )


async def compact_ledger(
    spec: AgentSpec,
    ports: ContextPorts,
    traits: ModelTraits,
    entries: Sequence[Entry],
    *,
    focus: str = "",
) -> Compacted | None:
    asked = replace(spec.compaction, enabled=True, keep_recent_turns=_KEPT_WHEN_ASKED)
    wanted = replace(spec, compaction=asked)
    made = compactor(wanted, ports, _budget(wanted, ports, traits), ports.offloader())
    shown = LedgerView(entries).render()
    if made is None or not made.cut(shown):
        return None
    return await made.compact(shown, tokens=estimate_entries(shown), reason="manual", focus=focus)


def compactor(
    spec: AgentSpec, ports: ContextPorts, budget: ContextBudget, offloader: ResultOffloader
) -> Compactor | None:
    if ports.summarize is None or not spec.compaction.enabled:
        return None
    return Compactor(
        summarize=ports.summarize,
        offloader=offloader,
        workspace=ports.workspace,
        keep_turns=spec.compaction.keep_recent_turns,
        roomy=budget.clear_at,
        target=budget.target,
        restore_files=spec.compaction.restore_files,
    )
