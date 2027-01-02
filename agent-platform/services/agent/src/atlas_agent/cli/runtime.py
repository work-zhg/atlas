from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncGenerator, AsyncIterator, Awaitable, Callable
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, Protocol
from uuid import UUID

from atlas_base import SYSTEM_BUSY, said
from atlas_engine.contracts.events import EventFactory, EventType, TraceEvent
from atlas_engine.contracts.tool_names import CHART_TOOL, RENDER_CHART
from atlas_engine.contracts.tools import ToolResult, ToolSpec
from atlas_engine.runtime.skill_events import SkillLoadTracker
from atlas_host import methods
from atlas_jsonrpc import ErrorCode, RpcFault

from ..approval import ApprovalService, OnlineApprovals
from ..browser.component import refresh_in_background
from ..charts import ChartContext, ChartTool
from ..errors import CapabilityUnavailable
from ..i18n import t
from ..providers.filesystem import make_workspace
from ..redisx import shared_notices
from .capabilities import CliCapabilities, CliCapabilityAssembly
from .host import CliHost, HostAccess, HostRouter, HostUnavailable, PodHost
from .link import CliSession, CliSessionStore, DbCliSessions, SessionLink
from .modes import ModeMapping
from .outcome import TurnAbort, TurnOutcome, failed
from .permission import ApprovalPort, PermissionAsk, PermissionDesk
from .translate.acp_v1 import CliUpdateTranslator
from .translate.platform_results import PlatformToolResults

if TYPE_CHECKING:
    from atlas_redis import RedisClient
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

    from ..executor.journal import SegmentJournal
    from ..executor.segment_data import Segment
    from ..sandbox.session_pod import PodProvider
    from ..settings import Settings
    from ..stream.relay import EventRelay

__all__ = ["CliRuntime"]

logger = logging.getLogger(__name__)

_POLL_S = 0.5
_PARK_AFTER_S = 120.0


class ApprovalFactory(Protocol):
    def __call__(self, run_id: UUID) -> ApprovalPort: ...


def _awaiting_sync(
    sessionmaker: async_sessionmaker[AsyncSession], run_id: UUID
) -> Callable[[], Awaitable[None]]:
    from ..repositories.run_record import RunRecordRepository

    async def sync() -> None:
        async with sessionmaker() as session:
            waiting = bool(await ApprovalService(session).pending(run_id))
            await RunRecordRepository(session).set_awaiting_user(run_id, waiting=waiting)
            await session.commit()

    return sync


class CliRuntime:
    def __init__(
        self,
        sessionmaker: async_sessionmaker[AsyncSession],
        settings: Settings,
        pods: PodProvider,
        *,
        devices: CliHost | None = None,
        approvals: ApprovalFactory | None = None,
        sessions: CliSessionStore | None = None,
        clock: Callable[[], datetime] | None = None,
        park_after_s: float = _PARK_AFTER_S,
    ) -> None:
        self._park_after_s = park_after_s
        self._sessionmaker = sessionmaker
        self._settings = settings
        self._hosts = HostRouter(PodHost(pods), devices)
        self._capabilities = CliCapabilityAssembly(settings, sessionmaker)
        self._approvals: ApprovalFactory = approvals or (
            lambda run_id: OnlineApprovals(sessionmaker, shared_notices(), run_id)
        )
        self._sessions: CliSessionStore = sessions or DbCliSessions(sessionmaker)
        self._clock = clock or (lambda: datetime.now(UTC))
        self._charts = ChartTool()

    async def run_turn(
        self,
        segment: Segment,
        *,
        run_id: UUID,
        redis: RedisClient,
        relay: EventRelay,
        journal: SegmentJournal,
        yielding: Callable[[], bool],
    ) -> AsyncGenerator[TraceEvent]:
        events = EventFactory(
            run_id, self._clock, start_seq=segment.start_seq, base_depth=segment.base_depth
        )
        spec = segment.spec
        cli = spec.cli
        published = segment.published
        if not published:
            yield events.make(
                EventType.RUN_STARTED,
                {
                    "agent_slug": spec.slug,
                    "agent_name": spec.name,
                    "model": cli.cli_type if cli else "",
                    "effort": None,
                    "thinking": "none",
                    "tools": sorted(spec.tool_names),
                    **(
                        {"permission_mode": ModeMapping.platform_mode(cli, segment.approval_mode)}
                        if cli
                        else {}
                    ),
                },
            )
        if cli is None:
            yield events.make(*failed("invalid_spec", t("cli.noConfig")))
            return
        try:
            caps = await self._capabilities.resolve(segment, redis)
        except CapabilityUnavailable as exc:
            logger.warning("run %s 的 CLI 能力装不上：%s", run_id, exc)
            yield events.make(*failed(CapabilityUnavailable.kind, exc.user_message))
            return
        told = [(e.type, e.data) for e in published]
        for kind, data in caps.notices:
            if (kind, data) not in told:
                yield events.make(kind, data)
        caps.permission_mode = ModeMapping.platform_mode(cli, segment.approval_mode)
        try:
            access = await self._hosts.ensure(segment.thread, cli, caps)
        except HostUnavailable as exc:
            logger.info("run %s 的运行位置用不了：%s", run_id, exc)
            yield events.make(*failed(exc.kind, said(exc)))
            return
        except Exception as exc:
            logger.warning("run %s 的会话 Pod 不可用：%s", run_id, exc)
            yield events.make(*failed("pod_unavailable", SYSTEM_BUSY))
            return

        turn_id = str(run_id)
        queue: asyncio.Queue[tuple[Any, ...]] = asyncio.Queue()
        desk = PermissionDesk(
            self._approvals(run_id),
            emit=lambda kind, data: queue.put_nowait(("event", kind, data)),
            run_id=run_id,
            awaiting=(
                _awaiting_sync(self._sessionmaker, run_id)
                if self._sessionmaker is not None
                else None
            ),
            announced=(
                str(e.data.get("approval_id"))
                for e in published
                if e.type is EventType.APPROVAL_REQUIRED
            ),
        )

        platform = PlatformToolResults()
        chart = self._chart_context(segment, run_id)

        def on_note(method: str, params: Any) -> None:
            if method == methods.PERMISSION_WITHDRAW and isinstance(params, dict):
                desk.withdraw(params.get("askId"), str(params.get("reason", "")))
            queue.put_nowait(("note", method, params))

        async def on_request(method: str, params: Any) -> Any:
            if method == methods.PERMISSION_ASK and isinstance(params, dict):
                if params.get("turnId") != turn_id:
                    return {"reject": True}
                return await desk.ask(PermissionAsk.of(params))
            if method == methods.TOOL_CALL and isinstance(params, dict):
                if params.get("turnId") != turn_id:
                    return {"content": "这次调用不属于进行中的一轮", "isError": True}
                name, artifact = str(params.get("name") or ""), None
                if name == RENDER_CHART and chart is not None:
                    drawn = await self._charts.call_online(params, chart)
                    answer, artifact = drawn.wire(), drawn.artifact
                elif (tool := caps.called_here.get(name)) is not None:
                    result = await call_here(tool, params.get("arguments"))
                    answer = {"content": result.content, "isError": result.is_error}
                    artifact = result.artifact
                else:
                    return await desk.call_tool(params)
                if artifact is not None:
                    call_id = str(params.get("callId") or "") or None
                    platform.keep(call_id, name, params.get("arguments"), artifact)
                return answer
            raise RpcFault(ErrorCode.METHOD_NOT_FOUND, f"不支持的方法：{method}")

        link = SessionLink(
            access,
            CliSession(
                segment.thread_id,
                agent_session_id=segment.cli_session_id,
                bridge_instance=segment.cli_bridge_instance,
                acked_seq=segment.cli_acked_seq,
            ),
            self._sessions,
            on_note=on_note,
            on_request=on_request,
            connect_timeout_s=self._settings.cli_ws_connect_timeout_s,
        )
        parked = False
        try:
            async for event in self._drive(
                link, queue, segment, caps, access, events, relay, run_id, platform, desk
            ):
                parked = event.type is EventType.RUN_SUSPENDED
                yield event
        finally:
            await link.close()
            if missed := platform.unclaimed():
                logger.warning("run %s 有图表没对上 CLI 的调用，界面不出图：%s", run_id, missed)
            if caps.browser is not None and not parked:
                refresh_in_background(self._settings, segment.thread)

    async def _drive(
        self,
        link: SessionLink,
        queue: asyncio.Queue[tuple[Any, ...]],
        segment: Segment,
        resolved: CliCapabilities,
        access: HostAccess,
        events: EventFactory,
        relay: EventRelay,
        run_id: UUID,
        platform: PlatformToolResults,
        desk: PermissionDesk,
    ) -> AsyncIterator[TraceEvent]:
        assert segment.spec.cli is not None
        cli = segment.spec.cli
        caps = access.caps
        turn_id = str(run_id)
        timeout = float(segment.spec.limits.timeout_s)
        parked = bool(segment.waiting_on)
        try:
            for kind, data in await link.join(
                mcp_servers=caps.mcp_servers,
                limits=caps.limits,
                takeover=parked or segment.takeover is not None,
                system_prompt_append=caps.system_prompt_append,
                platform_tools=caps.platform_tools,
            ):
                yield events.make(kind, data)
            await link.save_progress()
            if not parked:
                await link.start_turn(
                    turn_id,
                    _text_of(segment.input_content),
                    ModeMapping.to_cli(cli, segment.approval_mode),
                )
        except TurnAbort as abort:
            yield events.make(*abort.intent)
            return

        translator = CliUpdateTranslator(
            redact=resolved.credentials.redactor() if resolved.credentials is not None else None,
            platform=platform,
            clock=self._clock,
            spoke=segment.resume,
        )
        skills = SkillLoadTracker(segment.spec.skills)
        translator.recall(segment.published)
        for past in segment.published:
            skills.observe(past.type, past.data)
        cancel_sent = False

        async def reach() -> HostAccess:
            return await self._hosts.ensure(segment.thread, cli, resolved)

        async def cancelled() -> bool:
            return await relay.is_cancelled(run_id)

        loop = asyncio.get_running_loop()
        active_at = loop.time()
        while True:
            try:
                item = await asyncio.wait_for(queue.get(), _POLL_S)
                active_at = loop.time()
            except TimeoutError:
                item = None

            if item is not None and item[0] == "event":
                _, kind, data = item
                if kind is EventType.TOOL_FAILED:
                    if translator.answer.has_failed(data):
                        continue
                    translator.answer.note_failed(data)
                yield events.make(kind, data)
                continue
            if item is not None:
                _, method, params = item
                if not link.inbox.accept(params):
                    continue
                intents, outcome = await self._on_note(method, params, link, turn_id, translator)
                made: list[TraceEvent] = []
                for kind, data in intents:
                    made.append(events.make(kind, data))
                    made.extend(events.make(*extra) for extra in skills.observe(kind, data))
                for event in made[:-1]:
                    yield event
                if made:
                    yield made[-1].received_at(params.get("seq"))
                if outcome is not None:
                    for kind, data in outcome.terminal_events(translator, timeout):
                        yield events.make(kind, data)
                    await link.acknowledge(force=True)
                    return
                await link.acknowledge()
                continue

            await link.acknowledge()
            if link.closed and queue.empty():
                try:
                    reattached = await link.reconnect(reach, cancelled)
                except TurnAbort as abort:
                    yield events.make(*abort.intent)
                    return
                if not reattached:
                    stopped = TurnOutcome.user_cancelled()
                    for kind, data in stopped.terminal_events(translator, timeout):
                        yield events.make(kind, data)
                    return
                continue
            if not cancel_sent and await relay.is_cancelled(run_id):
                cancel_sent = True
                await link.cancel_turn(turn_id)
            if (
                access.outlives_link
                and not cancel_sent
                and loop.time() - active_at >= self._park_after_s
                and (waits := desk.waits())
            ):
                await link.acknowledge(force=True)
                for kind, data in translator.park(waits):
                    yield events.make(kind, data)
                return

    def _chart_context(self, segment: Segment, run_id: UUID) -> ChartContext | None:
        spec = segment.spec
        if CHART_TOOL not in spec.tool_names or spec.cli is None:
            return None
        thread = segment.thread
        files = (
            None
            if spec.cli.on_device
            else make_workspace(
                self._settings,
                thread.owner_uuid,
                thread.thread_uuid,
                thread.workspace_dir,
                space=thread.space_prefix,
            )
        )
        return ChartContext(thread_id=segment.thread_id, run_id=run_id, files=files, runtime="cli")

    async def _on_note(
        self,
        method: str,
        params: dict[str, Any],
        link: SessionLink,
        turn_id: str,
        translator: CliUpdateTranslator,
    ) -> tuple[list[tuple[EventType, dict[str, Any]]], TurnOutcome | None]:
        if method == methods.AGENT_UPDATE:
            if params.get("origin") == "turn" and params.get("turnId") == turn_id:
                update = params.get("update")
                return (translator.update(update) if isinstance(update, dict) else []), None
            return [], None
        if method == methods.TURN_STATE:
            if params.get("turnId") != turn_id:
                return [], None
            if params.get("state") == "ended":
                return [], TurnOutcome.of(params.get("outcome") or {})
            mode = params.get("mode")
            if params.get("state") == "running" and isinstance(mode, dict):
                return [(EventType.AGENT_MODE, ModeMapping.from_cli(mode))], None
            return [], None
        if method == methods.SESSION_STATE:
            agent = params.get("agent") or {}
            if params.get("state") == "ready":
                new_id = agent.get("agentSessionId")
                if new_id:
                    await link.remember(str(new_id))
                if agent.get("resumed") is False:
                    return [
                        (
                            EventType.SESSION_LOST,
                            {"reason": t("cli.lostContext")},
                        )
                    ], None
            return [], None
        if method == methods.SESSION_ENDED:
            cause = str(params.get("cause", ""))
            return [], TurnOutcome.session_ended(cause)
        return [], None


async def call_here(tool: ToolSpec, arguments: Any) -> ToolResult:
    if not isinstance(arguments, dict):
        return ToolResult.failed("参数要是对象，请按工具说明重新调用。")
    result = await tool.call(**arguments)
    return ToolResult(result) if isinstance(result, str) else result


def _text_of(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(str(block.get("text", "")) for block in content if isinstance(block, dict))
    return str(content)
