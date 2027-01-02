from __future__ import annotations

import asyncio
import logging
import uuid
from collections.abc import AsyncGenerator, Callable, Mapping, Sequence
from contextlib import aclosing
from datetime import UTC, datetime
from typing import Any, Protocol
from uuid import UUID

from atlas_engine.contracts import EngineError, InternalFailure
from atlas_engine.contracts.events import EventFactory, EventType, TraceEvent
from atlas_engine.contracts.journal import JournalBroken
from atlas_engine.contracts.spec import AgentSpec
from atlas_engine.kernel.emit import emit
from atlas_engine.kernel.loop import End, Ending, TurnLoop
from atlas_engine.kernel.outbox import Outbox
from atlas_engine.kernel.page import PageWriter
from atlas_engine.runtime.tool_registry import TOOL_REGISTRY

__all__ = ["CancelToken", "SegmentInput", "TurnDriver"]

logger = logging.getLogger(__name__)

type Notice = tuple[EventType, dict[str, Any]]


class CancelToken(Protocol):
    async def is_cancelled(self) -> bool: ...


class SegmentInput(Protocol):
    @property
    def spec(self) -> AgentSpec: ...
    @property
    def start_seq(self) -> int: ...
    @property
    def base_depth(self) -> int: ...
    @property
    def approval_mode(self) -> str | None: ...
    @property
    def undecided(self) -> Sequence[str]: ...


def _utcnow() -> datetime:
    return datetime.now(UTC)


class TurnDriver:
    def __init__(
        self,
        run_id: UUID,
        *,
        clock: Callable[[], datetime] = _utcnow,
        cancel_poll_s: float = 0.5,
    ) -> None:
        self._run_id = run_id
        self._clock = clock
        self._cancel_poll_s = cancel_poll_s
        self._events: EventFactory | None = None
        self.ending: Ending | None = None

    def begin(self, segment: SegmentInput) -> TraceEvent:
        self._events = EventFactory(
            self._run_id,
            self._clock,
            start_seq=segment.start_seq,
            base_depth=segment.base_depth,
        )
        return self.report(EventType.RUN_STARTED, _started(segment))

    def report(self, kind: EventType, data: dict[str, Any]) -> TraceEvent:
        if self._events is None:
            raise RuntimeError("先 begin 再发事件")
        return self._events.make(kind, data)

    def failed_before_start(
        self,
        segment: SegmentInput,
        *,
        kind: str,
        message: str,
        details: Mapping[str, Any] | None = None,
    ) -> list[TraceEvent]:
        started = [self.begin(segment)] if self._events is None else []
        failed = {"error_kind": kind, "message": message, "retryable": False, **(details or {})}
        return [*started, self.report(EventType.RUN_FAILED, failed)]

    async def run(
        self,
        loop: TurnLoop,
        *,
        cancel: CancelToken | None = None,
        notices: Sequence[Notice] = (),
    ) -> AsyncGenerator[TraceEvent]:
        for kind, data in notices:
            yield self.report(kind, data)
        async with aclosing(Outbox().stream(self._work(loop, cancel))) as sent:
            async for kind, data in sent:
                yield self.report(kind, data)

    async def _work(self, loop: TurnLoop, cancel: CancelToken | None) -> None:
        stop = asyncio.Event()
        watching = None
        if cancel is not None:
            if await cancel.is_cancelled():
                stop.set()
            watching = asyncio.create_task(self._watch(cancel, stop))
        try:
            self.ending = await loop.run(stop)
        except JournalBroken as exc:
            raise exc.__cause__ or exc from None
        except EngineError as exc:
            logger.warning("run %s 失败（%s）：%s", self._run_id, exc.kind, exc.message)
            self._failed(loop.page, exc)
            return
        except Exception:
            error_id = uuid.uuid4().hex[:12]
            logger.exception("run %s 出了没料到的错，错误编号 %s", self._run_id, error_id)
            self._failed(loop.page, InternalFailure(error_id))
            return
        finally:
            if watching is not None:
                watching.cancel()
        self._ended(loop.page, self.ending)

    async def _watch(self, cancel: CancelToken, stop: asyncio.Event) -> None:
        while not stop.is_set():
            await asyncio.sleep(self._cancel_poll_s)
            try:
                if await cancel.is_cancelled():
                    stop.set()
            except Exception:
                logger.warning("run %s 没查到有没有停止，下一次再查", self._run_id, exc_info=True)

    def _ended(self, page: PageWriter, ending: Ending) -> None:
        self._spent(page)
        said = {"partial_text_len": len(page.text)}
        match ending.end:
            case End.STOPPED:
                emit(EventType.RUN_CANCELLED, said)
            case End.SUSPENDED:
                if page.text:
                    emit(EventType.MESSAGE_COMPLETED, {"content": page.content()})
                waiting = [{"tool_call_id": id_, **wait} for id_, wait in ending.waits.items()]
                emit(EventType.RUN_SUSPENDED, {"waiting_on": waiting, **said})
            case End.FINISHED:
                emit(EventType.MESSAGE_COMPLETED, {"content": page.content()})
                done = {"total_tokens": _total(page), "text_len": len(page.text)}
                unmet = {"unmet": ending.unmet} if ending.unmet else {}
                emit(EventType.RUN_FINISHED, {**done, **unmet})
            case End.YIELDED:
                return

    def _failed(self, page: PageWriter, error: EngineError) -> None:
        self._spent(page)
        emit(
            EventType.RUN_FAILED,
            {
                "error_kind": error.kind,
                "message": error.message,
                "retryable": error.retryable,
                **error.details,
            },
        )

    def _spent(self, page: PageWriter) -> None:
        page.seal()
        if usage := page.usage():
            emit(EventType.USAGE_UPDATED, usage)


def _total(page: PageWriter) -> int:
    return int(page.usage().get("total_tokens") or 0)


def _started(segment: SegmentInput) -> dict[str, Any]:
    spec = segment.spec
    started: dict[str, Any] = {
        "agent_slug": spec.slug,
        "agent_name": spec.name,
        "model": spec.model.model,
        "params": dict(spec.model.params),
        "effort": spec.model.params.get("effort"),
        "thinking": spec.model.params.get("thinking") or "auto",
        "tools": sorted(spec.tool_names),
        "approval_mode": segment.approval_mode or spec.approval.default_mode,
        "undecided": list(segment.undecided),
    }
    if missing := TOOL_REGISTRY.unsupported(spec):
        started["unsupported_tools"] = missing
    return started
