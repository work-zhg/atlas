from __future__ import annotations

import logging
from collections.abc import AsyncGenerator, Awaitable, Callable
from typing import TYPE_CHECKING, Any, Protocol, runtime_checkable
from uuid import UUID

import anyio
from atlas_engine.contracts import EngineError, InvalidSpec
from atlas_engine.contracts.events import EventType
from atlas_engine.runtime.assemble import GraphBuilder
from atlas_engine.runtime.runner import TurnDriver

from ..errors import CapabilityUnavailable
from ..i18n import t
from ..stream.relay import RedisCancelToken

if TYPE_CHECKING:
    from atlas_engine.contracts.events import TraceEvent
    from atlas_engine.runtime.messages import Transcript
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
        transcript: Transcript | None = None,
    ) -> AsyncGenerator[TraceEvent]: ...


class NativeRuntime:
    def __init__(self, assembly: CapabilityAssembly) -> None:
        self._assembly = assembly

    async def run_turn(
        self,
        segment: Segment,
        *,
        run_id: UUID,
        redis: RedisClient,
        relay: EventRelay,
        transcript: Transcript | None = None,
    ) -> AsyncGenerator[TraceEvent]:
        driver = TurnDriver(run_id)
        notices: list[tuple[EventType, dict[str, Any]]] = []
        closers: list[Callable[[], Awaitable[None]]] = []
        try:
            try:
                segment = await self._assembly.with_models(segment)
                segment = await self._assembly.with_platform_services(
                    segment, redis=redis, notices=notices
                )
                segment = await self._assembly.with_knowledge(
                    segment, run_id=run_id, notices=notices
                )
                segment = await self._assembly.with_browser(segment)
                caps, titler = await self._assembly.capabilities(
                    segment,
                    run_id=run_id,
                    redis=redis,
                    relay=relay,
                    notices=notices,
                    closers=closers,
                )
                graph = GraphBuilder.build(segment.spec, caps)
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
            async for event in driver.run(
                graph,
                segment,
                cancel=RedisCancelToken(relay, run_id),
                titler=titler,
                transcript=transcript,
                notices=notices,
            ):
                yield event
        finally:
            await _close_all(closers)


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
