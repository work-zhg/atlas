from __future__ import annotations

import asyncio
import logging
from collections.abc import Mapping, Sequence
from typing import Any

from atlas_engine.contracts import ApprovalGate
from atlas_engine.contracts.calls import CallRecord, CallResult, CallStatus, Outcome, ToolCall
from atlas_engine.contracts.events import EventType
from atlas_engine.contracts.journal import Change, JournalBroken, Started, merged
from atlas_engine.contracts.permission import ToolEffect
from atlas_engine.contracts.tools import CallContext, OnBreak, ToolSpec
from atlas_engine.kernel.emit import emit
from atlas_engine.kernel.gates.base import GateStack, Held, Pass, Refused, Ruling
from atlas_engine.kernel.page import PageWriter
from atlas_engine.kernel.runner import CallRunner, Ran
from atlas_engine.kernel.stop import Stopped, unless_stopped
from atlas_engine.kernel.toolbox import Toolbox, checked
from atlas_engine.kernel.turn import Turn

__all__ = ["CallScheduler", "closed_results"]

logger = logging.getLogger(__name__)

AFTER_FAILURE = (
    "前面的操作（{name}）没有成功，这一步没有执行。看过前面的结果以后，需要的话重新调用。"
)
TAKEN_OVER = "执行 {name} 时中断，不知道是否已经完成。请先检查现在的状态，确认没有做，再重新调用。"
STOPPED_BEFORE = "用户点了停止，这一步没有执行。"
STOPPED_READING = "用户点了停止，没有等它的结果。"
STOPPED_CHANGING = "用户点了停止的时候它正在做，可能已经做了。继续之前先检查现在的状态。"
BROKE_BEFORE = "这次运行出错停下了，这一步没有执行。"
BROKE_CHANGING = "这次运行出错停下的时候它正在做，可能已经做了。继续之前先检查现在的状态。"
_GRACE_S = 10.0
_WAITED_FOR = (ToolEffect.WRITE, ToolEffect.PLAN, ToolEffect.EXECUTE)


def closed_results(records: Sequence[CallRecord], *, broke: bool = False) -> list[CallResult]:
    return [record.result or _stopped(record, broke=broke) for record in records]


def _stopped(record: CallRecord, *, broke: bool) -> CallResult:
    started = record.status is CallStatus.STARTED
    if broke:
        text = BROKE_CHANGING if started else BROKE_BEFORE
    else:
        text = STOPPED_CHANGING if started else STOPPED_BEFORE
    outcome = Outcome.UNKNOWN if started else Outcome.NOT_RUN
    return CallResult(record.call.id, record.call.name, text, outcome)


def _show(ruling: Ruling) -> None:
    if isinstance(ruling, Held) and ruling.ask is not None:
        emit(EventType.APPROVAL_REQUIRED, ruling.ask)


class CallScheduler:
    def __init__(
        self,
        toolbox: Toolbox,
        gates: GateStack,
        page: PageWriter,
        *,
        runner: CallRunner | None = None,
        approvals: ApprovalGate | None = None,
        concurrency: int = 4,
        grace_s: float = _GRACE_S,
    ) -> None:
        self.toolbox = toolbox
        self.gates = gates
        self.page = page
        self.runner = runner or CallRunner()
        self.approvals = approvals
        self.concurrency = max(1, concurrency)
        self.grace_s = grace_s

    def records(self, calls: Sequence[ToolCall]) -> tuple[CallRecord, ...]:
        return tuple(CallRecord(call, changes=self.toolbox.changes(call.name)) for call in calls)

    async def work(self, turn: Turn, stop: asyncio.Event) -> bool:
        shift = _Shift(self, turn, stop)
        walking = asyncio.create_task(shift.walk())
        stopping = asyncio.create_task(stop.wait())
        try:
            await asyncio.wait({walking, stopping}, return_when=asyncio.FIRST_COMPLETED)
            if not walking.done():
                shift.let_go()
                await asyncio.wait({walking}, timeout=self.grace_s)
            if walking.done():
                walking.result()
        finally:
            stopping.cancel()
            walking.cancel()
            await asyncio.gather(walking, return_exceptions=True)
            await shift.abandon()
        if stop.is_set():
            await shift.close()
        return all(record.settled for record in turn.batch)


class _Shift:
    def __init__(self, scheduler: CallScheduler, turn: Turn, stop: asyncio.Event) -> None:
        self._on = scheduler
        self._turn = turn
        self._stop = stop
        self._slots = asyncio.Semaphore(scheduler.concurrency)
        self._reading: set[asyncio.Task[None]] = set()
        self._doing: dict[str, tuple[ToolSpec, asyncio.Task[Ran | None]]] = {}
        self._book = _Book(turn)
        self._failed: str | None = None
        self._held = False

    async def walk(self) -> None:
        try:
            rulings = await unless_stopped(self._admit(), self._stop)
        except Stopped:
            return
        # 逐个：单子有先后，改东西的要等前面的都做完
        for record in self._turn.batch:
            if self._stop.is_set():
                break
            if record.result is not None:
                self._note(record, record.result)
                continue
            await self._take(record, rulings.get(record.call.id))
        await self._read_all()

    async def _admit(self) -> dict[str, Ruling]:
        asked = [
            record
            for record in self._turn.batch
            if not record.settled and record.status is CallStatus.OPEN
        ]
        # 逐个：每张单子各有各的关卡，审核模型一次只看一张
        rulings = await asyncio.gather(*(self._rule(record) for record in asked))
        for ruling in rulings:
            _show(ruling)
        return {record.call.id: ruling for record, ruling in zip(asked, rulings, strict=True)}

    async def _rule(self, record: CallRecord) -> Ruling:
        wait = self._turn.waits.get(record.call.id)
        gates = self._on.gates
        if wait is not None and wait.get("reason") == "subagent":
            return await gates.enter(self._turn, record.call)
        return await gates.admit(self._turn, record.call)

    async def _take(self, record: CallRecord, ruling: Ruling | None) -> None:
        call = record.call
        match ruling:
            case Refused(result=result, state=state):
                await self._finish(record, Ran(result, state))
            case Held() if self._failed and record.changes and ruling.blocks:
                await self._withdraw(ruling)
                await self._finish(record, self._after_failure(call))
            case Held():
                self._turn.waits[call.id] = ruling.wait
                self._held = self._held or ruling.blocks
            case _:
                self._turn.waits.pop(call.id, None)
                args = ruling.args if isinstance(ruling, Pass) else None
                if not record.changes:
                    self._start_reading(record, args)
                elif not self._held:
                    await self._change(record, args)

    def _start_reading(self, record: CallRecord, args: dict[str, Any] | None) -> None:
        async def read() -> None:
            async with self._slots:
                if not self._stop.is_set():
                    await self._perform(record, args)

        task = asyncio.create_task(read())
        self._reading.add(task)

    async def _read_all(self) -> None:
        reading, self._reading = self._reading, set()
        if not reading:
            return
        done, left = await asyncio.wait(reading, return_when=asyncio.FIRST_EXCEPTION)
        for task in left:
            task.cancel()
        await asyncio.gather(*left, return_exceptions=True)
        for task in done:
            task.result()

    async def _change(self, record: CallRecord, args: dict[str, Any] | None) -> None:
        await self._read_all()
        if self._stop.is_set():
            return
        if self._failed and record.status is CallStatus.OPEN:
            await self._finish(record, self._after_failure(record.call))
            return
        ruling = await self._on.gates.enter(self._turn, record.call)
        if isinstance(ruling, Refused):
            await self._finish(record, Ran(ruling.result, ruling.state))
        elif isinstance(ruling, Held):
            _show(ruling)
            self._turn.waits[record.call.id] = ruling.wait
            self._held = self._held or ruling.blocks
        else:
            await self._perform(record, args)

    async def _perform(self, record: CallRecord, args: dict[str, Any] | None) -> None:
        call = record.call
        tool = self._on.toolbox.find(call.name)
        if tool is None:
            await self._finish(record, self._taken_over(call))
            return
        given = args if args is not None else checked(tool, call.args)[0]
        doing = asyncio.create_task(self._run(tool, record, given))
        self._doing[call.id] = (tool, doing)
        try:
            await asyncio.wait({doing})
        finally:
            self._doing.pop(call.id, None)
            if not doing.done():
                doing.cancel()
                await asyncio.gather(doing, return_exceptions=True)
        if doing.cancelled():
            await self._finish(record, self._dropped(tool, call))
            return
        await self._finish(record, doing.result() or self._taken_over(call))

    async def _run(self, tool: ToolSpec, record: CallRecord, args: dict[str, Any]) -> Ran | None:
        call, runner = record.call, self._on.runner

        async def begin(mark: Mapping[str, Any]) -> None:
            await self._book.write(Change(started=(Started(call.id, dict(mark)),)))

        context = CallContext(
            call.id, begin, seen=self._turn.seen_version, stop=self._stop, state=self._turn.state
        )
        if record.status is CallStatus.STARTED:
            if tool.marks_itself:
                found = await runner.attach(tool, call, args, record.mark, context)
                if found is not None:
                    return found
            elif tool.on_break is OnBreak.UNKNOWN:
                return None
        if tool.changes and not tool.marks_itself:
            await self._book.write(Change(started=(Started(call.id),)))
        return await runner.run(tool, call, args, context)

    async def _finish(self, record: CallRecord, ran: Ran) -> None:
        result = await self._on.gates.dress(self._turn, record.call, ran.result)
        self._note(record, result)
        self._on.page.done(result, ran.state)
        await self._book.write(Change(finished=(result,), state=ran.state))

    def _note(self, record: CallRecord, result: CallResult) -> None:
        if record.changes and result.outcome is not Outcome.DONE and not self._held:
            self._failed = self._failed or record.call.name

    def _after_failure(self, call: ToolCall) -> Ran:
        text = AFTER_FAILURE.format(name=self._failed)
        return Ran(CallResult(call.id, call.name, text, Outcome.NOT_RUN))

    def _taken_over(self, call: ToolCall) -> Ran:
        text = TAKEN_OVER.format(name=call.name)
        return Ran(CallResult(call.id, call.name, text, Outcome.UNKNOWN))

    def _dropped(self, tool: ToolSpec, call: ToolCall) -> Ran:
        if tool.changes:
            return Ran(CallResult(call.id, call.name, STOPPED_CHANGING, Outcome.UNKNOWN))
        return Ran(CallResult(call.id, call.name, STOPPED_READING, Outcome.NOT_RUN))

    async def _withdraw(self, *held: Held) -> None:
        tokens = [item.wait["token"] for item in held if item.wait["reason"] == "approval"]
        if tokens and self._on.approvals is not None:
            await self._on.approvals.withdraw(tokens)

    def let_go(self) -> None:
        for tool, doing in self._doing.values():
            if tool.effect not in _WAITED_FOR:
                doing.cancel()

    async def abandon(self) -> None:
        left = [*self._reading, *(doing for _, doing in self._doing.values())]
        for task in left:
            task.cancel()
        await asyncio.gather(*left, return_exceptions=True)

    async def close(self) -> None:
        turn = self._turn
        left = [record for record in turn.batch if not record.settled]
        if not left:
            return
        await self._withdraw(
            *(Held(turn.waits[r.call.id]) for r in left if r.call.id in turn.waits)
        )
        results = closed_results(left)
        for result in results:
            self._on.page.done(result, {})
        await self._book.write(Change(finished=tuple(results)))


class _Book:
    def __init__(self, turn: Turn) -> None:
        self._turn = turn
        self._queue: list[tuple[Change, asyncio.Future[None]]] = []
        self._writing = False

    async def write(self, change: Change) -> None:
        mine: asyncio.Future[None] = asyncio.get_running_loop().create_future()
        self._queue.append((change, mine))
        if not self._writing:
            await asyncio.shield(asyncio.create_task(self._flush()))
        await mine

    async def _flush(self) -> None:
        self._writing = True
        try:
            while self._queue:
                batch, self._queue = self._queue, []
                try:
                    await self._turn.commit(merged([change for change, _ in batch]))
                except JournalBroken as broken:
                    for _, mine in batch:
                        if not mine.done():
                            mine.set_exception(broken)
                    continue
                for _, mine in batch:
                    if not mine.done():
                        mine.set_result(None)
        finally:
            self._writing = False
