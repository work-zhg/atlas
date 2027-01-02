from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable, Mapping, Sequence
from typing import Any

from atlas_engine.contracts.calls import CallResult, ToolCall
from atlas_engine.contracts.errors import ContextOverflow
from atlas_engine.contracts.events import EventType
from atlas_engine.contracts.journal import Change
from atlas_engine.contracts.ledger import (
    REWRITE_INPUTS,
    REWRITE_RESULTS,
    Entry,
    EntryKind,
    Opening,
)
from atlas_engine.contracts.model import Usage
from atlas_engine.i18n import t
from atlas_engine.kernel.context.budget import (
    CONTEXT_STATE,
    ContextBudget,
    Level,
    Measure,
    composition,
)
from atlas_engine.kernel.context.clearing import ResultClearing
from atlas_engine.kernel.context.compactor import Compactor
from atlas_engine.kernel.context.offload import ResultOffloader
from atlas_engine.kernel.emit import emit
from atlas_engine.kernel.gates.base import Gate
from atlas_engine.kernel.ledger import LedgerView
from atlas_engine.kernel.measure import estimate_entries
from atlas_engine.kernel.turn import Turn

__all__ = ["ContextGate"]

logger = logging.getLogger(__name__)

_REFILLS = "refills"
_MAX_REFILLS = 3
_SOON_STEPS = 2
_WORTH_CLEARING = 0.05
_QUOTED = 40


class ContextGate(Gate):
    def __init__(
        self,
        offloader: ResultOffloader,
        *,
        reopen: Callable[[], Awaitable[Opening]] | None = None,
        budget: ContextBudget | None = None,
        clearing: ResultClearing | None = None,
        compactor: Compactor | None = None,
        cache_expired: bool = False,
    ) -> None:
        self._offloader = offloader
        self._reopen = reopen
        self._budget = budget
        self._clearing = clearing
        self._compactor = compactor
        self._idle = cache_expired

    async def before_step(self, turn: Turn) -> None:
        await self._long_inputs(turn)
        if self._budget is None:
            return
        entries = turn.view.render()
        measured = self._budget.measure(entries, turn.opening, turn.state)
        level = self._budget.level(measured.tokens)
        idle, self._idle = self._idle, False
        if level is not Level.NORMAL or idle:
            reason = "idle" if level is Level.NORMAL else "threshold"
            tokens = await self._clear(turn, entries, measured.tokens, level, reason)
            if self._budget.level(tokens) is Level.COMPACT:
                await self._compact(turn, tokens, "threshold")

    async def shrink(self, turn: Turn) -> bool:
        if self._budget is None or self._compactor is None:
            return False
        entries = turn.view.render()
        measured = self._budget.measure(entries, turn.opening, turn.state)
        await self._compact(turn, measured.tokens, "overflow")
        return True

    async def dress(self, turn: Turn, call: ToolCall, result: CallResult) -> CallResult:
        return await self._offloader.single(result)

    async def gather(self, turn: Turn, results: Sequence[CallResult]) -> Sequence[CallResult]:
        return await self._offloader.batch(results)

    def after_reply(self, turn: Turn, usage: Usage) -> Mapping[str, Any]:
        if self._budget is None:
            return {}
        entries = turn.view.render()
        measured = (
            Measure(usage.prompt, "usage")
            if usage.prompt
            else self._budget.measure(entries, turn.opening, turn.state)
        )
        emit(
            EventType.CONTEXT_USAGE,
            {
                "tokens": measured.tokens,
                "basis": measured.basis,
                "input_tokens": usage.prompt,
                "output_tokens": usage.output_tokens,
                "context_window": self._budget.window,
                "window_assumed": self._budget.assumed,
                "effective_window": self._budget.effective,
                "thresholds": self._budget.thresholds(),
                "composition": composition(entries, turn.opening),
            },
        )
        return ContextBudget.known(usage)

    async def _long_inputs(self, turn: Turn) -> None:
        last = max(
            (i for i, entry in enumerate(turn.entries) if entry.kind is EntryKind.REPLY), default=-1
        )
        known = turn.view.shortened
        fresh = [
            entry
            for entry in turn.entries[last + 1 :]
            if entry.kind is EntryKind.USER and entry.seq and str(entry.seq) not in known
        ]
        shown: dict[str, str] = {}
        # 逐个：只有超长的才写文件，一段里最多几条
        for entry in fresh:
            if (preview := await self._offloader.user_input(entry)) is not None:
                shown[str(entry.seq)] = preview
        if shown:
            await turn.add(self._rewrite(turn, {"type": REWRITE_INPUTS, "inputs": shown}))

    async def _clear(
        self, turn: Turn, entries: Sequence[Entry], tokens: int, level: Level, reason: str
    ) -> int:
        if self._clearing is None or self._budget is None:
            return tokens
        cleared, freed = self._clearing.plan(entries)
        worth = self._budget.effective * _WORTH_CLEARING if level is Level.CLEAR else 1
        if not cleared or freed < worth:
            return tokens
        left = max(0, tokens - freed)
        state = {CONTEXT_STATE: {"tokens": left}} if turn.state.get(CONTEXT_STATE) else {}
        emit(
            EventType.CONTEXT_CLEARED,
            {"cleared": len(cleared), "tokens_freed": freed, "reason": reason},
        )
        await turn.add(
            self._rewrite(turn, {"type": REWRITE_RESULTS, "results": cleared}), state=state
        )
        return left

    async def _compact(self, turn: Turn, tokens: int, reason: str) -> None:
        if self._compactor is None or self._budget is None:
            return
        refills = self._refilled(turn)
        compacted = await self._compactor.compact(
            turn.view.render(), tokens=tokens, reason=reason, state=turn.state, name=turn.run_id
        )
        opening = await self._reopen() if self._reopen is not None else None
        entry = Entry(EntryKind.REWRITE, compacted.entry.content, run_id=turn.run_id)
        after = LedgerView([*turn.entries, entry], opening or turn.opening).render()
        left = self._budget.measure(after, opening or turn.opening, {}).tokens
        if left > self._budget.effective:
            raise ContextOverflow(_too_big(after))
        emit(EventType.CONTEXT_COMPACTED, {**compacted.event, "tokens_after": left})
        await turn.commit(
            Change(
                entries=(entry,),
                opening=opening,
                compacted=True,
                state={CONTEXT_STATE: {}, _REFILLS: refills},
            )
        )

    def _refilled(self, turn: Turn) -> dict[str, int]:
        step = int((turn.state.get("spent") or {}).get("steps") or 0)
        last = turn.state.get(_REFILLS) or {}
        soon = bool(last) and step - int(last["step"]) <= _SOON_STEPS
        times = int(last["times"]) + 1 if soon else 1
        if times > _MAX_REFILLS:
            raise ContextOverflow(t("model.contextRefills"))
        return {"step": step, "times": times}

    def _rewrite(self, turn: Turn, block: dict[str, Any]) -> Entry:
        return Entry(EntryKind.REWRITE, [block], run_id=turn.run_id)


def _too_big(entries: Sequence[Entry]) -> str:
    biggest = max(entries, key=lambda entry: estimate_entries([entry]))
    quoted = " ".join(biggest.text.split())[:_QUOTED]
    if biggest.kind is EntryKind.USER and quoted:
        return t("model.contextLongMessage", quoted=quoted)
    return t("model.contextTooLong")
