from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import aclosing
from dataclasses import replace
from typing import TYPE_CHECKING, Any, Protocol, runtime_checkable
from uuid import UUID

import anyio
from atlas_engine.contracts import EngineError, InvalidSpec
from atlas_engine.contracts.capability import STAGE_PREPARE, STAGE_SELECT
from atlas_engine.contracts.events import EventType
from atlas_engine.runtime import TurnBuilder, TurnDriver, TurnStart, extract_text

from ..errors import CapabilityUnavailable
from ..i18n import t
from ..stream.relay import RedisCancelToken

if TYPE_CHECKING:
    from atlas_engine.contracts.capability import SelectionResult
    from atlas_engine.contracts.events import TraceEvent
    from atlas_engine.contracts.journal import Journal
    from atlas_redis import RedisClient

    from ..stream.relay import EventRelay
    from .assembly import CapabilityAssembly
    from .segment_data import Segment

__all__ = ["AgentRuntime", "NativeRuntime", "select_runtime"]


logger = logging.getLogger(__name__)


@runtime_checkable
class AgentRuntime(Protocol):
    def run_turn(
        self,
        segment: Segment,
        *,
        run_id: UUID,
        redis: RedisClient,
        relay: EventRelay,
        journal: Journal,
        yielding: Callable[[], bool],
    ) -> AsyncGenerator[TraceEvent]: ...


class NativeRuntime:
    def __init__(self, assembly: CapabilityAssembly, *, builder: TurnBuilder | None = None) -> None:
        self._assembly = assembly
        self._builder = builder or TurnBuilder()

    async def run_turn(
        self,
        segment: Segment,
        *,
        run_id: UUID,
        redis: RedisClient,
        relay: EventRelay,
        journal: Journal,
        yielding: Callable[[], bool],
    ) -> AsyncGenerator[TraceEvent]:
        driver = TurnDriver(run_id)
        notices: list[tuple[EventType, dict[str, Any]]] = []
        closers: list[Callable[[], Awaitable[None]]] = []
        picking: asyncio.Task[tuple[SelectionResult, int]] | None = None
        try:
            try:
                segment = await self._assembly.with_models(segment)
                yield driver.begin(segment)
                began = time.monotonic()
                yield driver.report(EventType.STAGE_STARTED, {"stage": STAGE_PREPARE})
                segment = await self._assembly.with_platform_services(
                    segment, redis=redis, notices=notices
                )
                known, chosen = await asyncio.gather(
                    self._assembly.with_knowledge(segment, run_id=run_id, notices=notices),
                    self._assembly.with_pool(segment, redis=redis),
                )
                segment = replace(chosen, knowledge=known.knowledge)
                pool = segment.pool
                if pool is not None and pool.wants_selection and not segment.resume:
                    yield driver.report(
                        EventType.STAGE_STARTED, {"stage": STAGE_SELECT, "total": pool.size}
                    )
                    question = extract_text(segment.input_content)
                    picking = asyncio.create_task(_timed(pool.select(question)))
                segment = await self._assembly.with_browser(segment)
                made = await self._assembly.capabilities(
                    segment,
                    run_id=run_id,
                    redis=redis,
                    relay=relay,
                    yielding=yielding,
                    notices=notices,
                    closers=closers,
                )
                if picking is not None and pool is not None:
                    picked, spent = await picking
                    yield driver.report(
                        EventType.STAGE_COMPLETED,
                        {"stage": STAGE_SELECT, "duration_ms": spent, **picked.event},
                    )
                    for opened in pool.opened():
                        yield driver.report(EventType.SKILL_LOADED, opened)
                loop = self._builder.build(
                    segment.spec,
                    made.capabilities,
                    _start(segment, run_id, made.version),
                    journal,
                )
                yield driver.report(
                    EventType.STAGE_COMPLETED,
                    {"stage": STAGE_PREPARE, "duration_ms": _since(began)},
                )
            except Exception as exc:
                kind, message, details = _classify_assembly_error(exc)
                for event in driver.failed_before_start(
                    segment,
                    kind=kind,
                    message=message,
                    details=details,
                ):
                    yield event
                return
            turn = driver.run(loop, cancel=RedisCancelToken(relay, run_id), notices=notices)
            async with aclosing(turn) as events:
                async for event in events:
                    yield event
        finally:
            if picking is not None:
                picking.cancel()
            await _close_all(closers)


def _start(segment: Segment, run_id: UUID, version: str) -> TurnStart:
    return TurnStart(
        run_id=str(run_id),
        entries=segment.entries,
        calls=segment.calls,
        waits=segment.waiting_on,
        decisions=segment.decisions,
        state=segment.run_state,
        opening=segment.opening,
        version=version,
        approval_mode=segment.approval_mode,
    )


async def _timed(work: Awaitable[SelectionResult]) -> tuple[SelectionResult, int]:
    began = time.monotonic()
    found = await work
    return found, _since(began)


def _since(began: float) -> int:
    return int((time.monotonic() - began) * 1000)


async def _close_all(closers: list[Callable[[], Awaitable[None]]]) -> None:
    with anyio.CancelScope(shield=True):
        for close in reversed(closers):
            try:
                await close()
            except Exception:
                logger.warning("Run 段收尾失败", exc_info=True)


def _classify_assembly_error(exc: Exception) -> tuple[str, str, dict[str, object]]:
    if isinstance(exc, EngineError):
        logger.warning("run 装配失败：%s", exc.message)
        return exc.kind, exc.message, dict(exc.details)
    if isinstance(exc, CapabilityUnavailable):
        logger.warning("run 装配失败：%s", exc)
        return CapabilityUnavailable.kind, exc.user_message, {}
    logger.exception("run 装配时发生未预期的异常")
    return "internal_error", t("run.internalError"), {}


def select_runtime(
    segment: Segment, *, native: NativeRuntime, cli: AgentRuntime | None = None
) -> AgentRuntime:
    if segment.spec.kind == "cli":
        if cli is None:
            msg = t("cli.noRuntime")
            raise InvalidSpec(msg, agent=segment.spec.slug)
        return cli
    return native
