from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from atlas_engine.contracts.calls import calls_in
from atlas_engine.contracts.errors import LimitExceeded, ModelOutputTruncated
from atlas_engine.contracts.events import EventType
from atlas_engine.contracts.journal import Change, Committed
from atlas_engine.contracts.ledger import Entry, EntryKind
from atlas_engine.contracts.model import Reply, StopReason
from atlas_engine.contracts.suspension import WaitingOn
from atlas_engine.i18n import t
from atlas_engine.kernel.asking import Asker
from atlas_engine.kernel.emit import emit
from atlas_engine.kernel.finish import FINISH_STATE, FinishCheck
from atlas_engine.kernel.gates.base import GateStack
from atlas_engine.kernel.gates.context import ContextGate
from atlas_engine.kernel.opening import OpeningKeeper
from atlas_engine.kernel.page import PageWriter
from atlas_engine.kernel.repeat import RepeatWatch
from atlas_engine.kernel.scheduler import CallScheduler
from atlas_engine.kernel.stop import Stopped, unless_stopped
from atlas_engine.kernel.turn import Turn

__all__ = ["SPENT_STATE", "End", "Ending", "Limits", "TurnLoop", "budget_notes"]

logger = logging.getLogger(__name__)

SPENT_STATE = "spent"
_WARN_RATIO = 0.8
STOPPED_HERE = "（用户在这里让我停下了）"

_STEPS_WARNING = (
    "已用 {used}/{limit} 步（每次调用模型算一步），快到上限了，到了会直接中断。请尽快收尾：先把已经"
    "完成的结果整理好告诉用户；没做完的说明卡在哪、需要用户决定什么。不要再做没把握的重复尝试。"
)
_TOKENS_WARNING = (
    "这一轮已用 {used}/{limit} tokens（不含缓存命中），快到上限了，到了会直接中断。请尽快收尾：先把"
    "已经完成的结果整理好告诉用户；没做完的说明卡在哪、需要用户决定什么。不要再做没把握的重复尝试。"
)


class End(StrEnum):
    FINISHED = "finished"
    SUSPENDED = "suspended"
    STOPPED = "stopped"
    YIELDED = "yielded"


@dataclass(frozen=True)
class Ending:
    end: End
    waits: WaitingOn = field(default_factory=dict)
    unmet: str = ""


@dataclass(frozen=True)
class Limits:
    steps: int = 40
    tokens: int | None = 500_000


@dataclass(frozen=True)
class _Spent:
    steps: int = 0
    tokens: int = 0

    @classmethod
    def of(cls, state: Mapping[str, Any]) -> _Spent:
        kept = state.get(SPENT_STATE) or {}
        return cls(int(kept.get("steps") or 0), int(kept.get("tokens") or 0))


def budget_notes(limits: Limits) -> Callable[[Turn], Sequence[tuple[str, str, str]]]:
    def notes(turn: Turn) -> list[tuple[str, str, str]]:
        spent = _Spent.of(turn.state)
        found = []
        if spent.steps >= limits.steps * _WARN_RATIO:
            text = _STEPS_WARNING.format(used=spent.steps, limit=limits.steps)
            found.append(("step_budget", turn.run_id, text))
        if limits.tokens is not None and spent.tokens >= limits.tokens * _WARN_RATIO:
            text = _TOKENS_WARNING.format(used=spent.tokens, limit=limits.tokens)
            found.append(("token_budget", turn.run_id, text))
        return found

    return notes


class TurnLoop:
    def __init__(
        self,
        turn: Turn,
        *,
        asker: Asker,
        scheduler: CallScheduler,
        gates: GateStack,
        context: ContextGate,
        keeper: OpeningKeeper,
        page: PageWriter,
        finish: FinishCheck | None = None,
        repeat: RepeatWatch | None = None,
        limits: Limits | None = None,
        yielding: Callable[[], bool] = lambda: False,
        reopened: bool = False,
    ) -> None:
        self.turn = turn
        self.page = page
        self._asker = asker
        self._scheduler = scheduler
        self._gates = gates
        self._context = context
        self._keeper = keeper
        self._finish = finish or FinishCheck()
        self._repeat = repeat or RepeatWatch()
        self._limits = limits or Limits()
        self._yielding = yielding
        self._reopened = reopened

    async def run(self, stop: asyncio.Event) -> Ending:
        turn = self.turn
        try:
            if turn.calls and not await self._batch(stop):
                return Ending(End.SUSPENDED, dict(turn.waits))
            if (said := self._said_before()) is not None:
                self.page.recall(said)
                if not await unless_stopped(self._sent_back(said), stop):
                    return self._finished()
            # 逐步：一步问一次模型、跑一批单子，做完一步才有下一步
            while True:
                if stop.is_set():
                    raise Stopped
                if self._yielding():
                    return Ending(End.YIELDED)
                self._repeat.check(turn)
                self._afford()
                await unless_stopped(self._prepare(), stop)
                reply = await self._ask(stop)
                committed = await self._record(reply)
                if reply.stop is StopReason.MAX_OUTPUT:
                    raise ModelOutputTruncated(t("model.outputCut"))
                if reply.calls:
                    if not await self._batch(stop):
                        return Ending(End.SUSPENDED, dict(turn.waits))
                    continue
                if committed.inputs:
                    continue
                if not await unless_stopped(self._sent_back(reply.text), stop):
                    return self._finished()
        except Stopped:
            return Ending(End.STOPPED)

    def _finished(self) -> Ending:
        known = self.turn.state.get(FINISH_STATE) or {}
        return Ending(End.FINISHED, unmet=str(known.get("unmet") or ""))

    def _said_before(self) -> str | None:
        last = self.turn.entries[-1] if self.turn.entries else None
        if last is None or last.kind is not EntryKind.REPLY or last.run_id != self.turn.run_id:
            return None
        return None if calls_in(last.content) else last.text

    def _afford(self) -> None:
        spent, limits = _Spent.of(self.turn.state), self._limits
        if spent.steps >= limits.steps:
            raise LimitExceeded(
                t("limit.steps", max_steps=limits.steps),
                max_steps=limits.steps,
                steps_used=spent.steps,
            )
        if limits.tokens is not None and spent.tokens > limits.tokens:
            raise LimitExceeded(
                t("limit.tokens", tokens=spent.tokens, max_tokens=limits.tokens),
                total_tokens=spent.tokens,
                max_total_tokens=limits.tokens,
            )

    async def _prepare(self) -> None:
        if self._reopened:
            await self.turn.commit(Change(opening=self.turn.opening))
            self._reopened = False
        await self._gates.before_step(self.turn)
        if (entry := self._keeper.notices(self.turn)) is not None:
            await self.turn.add(entry)

    async def _ask(self, stop: asyncio.Event) -> Reply:
        try:
            return await unless_stopped(self._asker.ask(self.turn), stop)
        except Stopped:
            self.page.seal()
            if shown := self.page.step_text:
                await self.turn.add(self._cut_short(shown))
            raise

    def _cut_short(self, shown: str) -> Entry:
        traits = self.turn.traits
        return Entry(
            EntryKind.REPLY,
            [{"type": "text", "text": shown}, {"type": "text", "text": STOPPED_HERE}],
            protocol=traits.protocol,
            model=traits.name,
            run_id=self.turn.run_id,
        )

    async def _record(self, reply: Reply) -> Committed:
        turn, calls = self.turn, reply.calls
        spent = _Spent.of(turn.state)
        self.page.answered(reply.spent)
        measured = self._context.after_reply(turn, reply.usage)
        self.page.opened(calls)
        known = {"steps": spent.steps + 1, "tokens": spent.tokens + reply.spent.fresh}
        committed = await turn.commit(
            Change(
                entries=(reply.entry(turn.traits.name, run_id=turn.run_id),)
                if reply.content
                else (),
                opened=self._scheduler.records(calls),
                state={SPENT_STATE: known, **measured},
                take_inputs=not calls,
            )
        )
        self._heard(committed)
        return committed

    async def _batch(self, stop: asyncio.Event) -> bool:
        turn = self.turn
        if not await self._scheduler.work(turn, stop):
            return False
        batch = turn.batch
        results = [record.result for record in batch if record.result is not None]
        results = list(await self._gates.gather(turn, results))
        await self._gates.settled(turn, results)
        state, repeated = self._repeat.seen(turn, batch)
        self._heard(
            await turn.settle(
                results, [repeated] if repeated else [], state=state, take_inputs=not stop.is_set()
            )
        )
        if stop.is_set():
            raise Stopped
        return True

    def _heard(self, committed: Committed) -> None:
        if committed.taken:
            emit(EventType.INPUT_TAKEN, {"inputs": [dict(item) for item in committed.taken]})

    async def _sent_back(self, said: str) -> bool:
        room = _Spent.of(self.turn.state).steps < self._limits.steps * _WARN_RATIO
        review = await self._finish.review(self.turn, said, room=room)
        if review.entry is None and not review.state:
            return False
        entries = (review.entry,) if review.entry is not None else ()
        committed = await self.turn.commit(
            Change(entries=entries, state=review.state, take_inputs=True)
        )
        self._heard(committed)
        return review.entry is not None or bool(committed.inputs)
