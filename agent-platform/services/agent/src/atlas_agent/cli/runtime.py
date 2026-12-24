"""CLI 运行时 · 一轮的编排（c4-model/agent/cli-runtime/code-cli-runtime-turn.html）。

对 Run 执行器来说它和原生运行时是同一个接口（AgentRuntime）：给它一段，拿回一串平台事件，最后
一条是终止事件。顺序固定：

    检查 CLI 配置 → 解析本轮能力（CliCapabilityAssembly）→ 确保 Pod → 接上会话（SessionLink）
      → 开一轮（turnId = run id，重复提交安全）
      → 收通知：内容交给翻译（CliUpdateTranslator）、权限请求交给权限转发（PermissionDesk）、
        平台工具的调用（tool.call）按工具名交给提供它的组件（request_takeover → 浏览器接管、
        render_chart → 图表，界面结果记进 PlatformToolResults 留给翻译补上）、
        用户取消转成 turn.cancel
      → 按结果产出终止事件（TurnOutcome）

轮次的计时、取消流程、CLI 崩溃重启都在 Pod 里的 bridge，这里只提要求、解读结果。和原生运行时
一样不落库、不发布、不管锁；唯一的写库是会话的接续信息（cli_session，上游连接领域管）。

★ 一轮没有时间上限，审批没有等待上限，断线重连没有窗口：CLI 在干活就不中断，审批只由人决定，
  断线只是通道断了（这一轮在 Pod 里照常进行）。一轮只在这几种情况下结束：CLI 自己结束或报错、
  CLI 进程死了、静默检测判定卡死、用户取消、bridge 重启或 Pod 没了。
★ 等人不占地方：审批两分钟没人处理，这一轮就挂起（和原生一样），让出执行槽和并发份额；CLI 在 Pod
  里照常等着。有结果后换一段 attach 回去，bridge 补发同一个询问，直接拿到结果接着跑。
★ 换实例接管：接手的实例从 cli_session 读出 bridge 实例和确认点 attach 回去、从确认点之后补发 ——
  那一轮在 Pod 里一直在跑，接管只是把事件流接回来，工具不会重复执行。
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncGenerator, AsyncIterator, Awaitable, Callable
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, Protocol
from uuid import UUID

from atlas_engine.contracts import SYSTEM_BUSY
from atlas_engine.contracts.events import EventFactory, EventType, TraceEvent
from atlas_engine.contracts.tool_names import CHART_TOOL, RENDER_CHART
from atlas_engine.runtime.skill_events import SkillLoadTracker
from atlas_host import methods
from atlas_jsonrpc import ErrorCode, RpcFault

from ..approval import ApprovalService, OnlineApprovals
from ..browser.component import refresh_in_background
from ..charts import ChartContext, ChartTool
from ..errors import CapabilityUnavailable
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

    from ..executor.segment_data import Segment
    from ..sandbox.session_pod import PodProvider
    from ..settings import Settings
    from ..stream.relay import EventRelay

__all__ = ["CliRuntime"]

logger = logging.getLogger(__name__)

#: 取消信号的轮询间隔（等的是远端的一轮，要主动问）
_POLL_S = 0.5
#: 在等人、而且 CLI 这么久没有别的动静，就把这一轮挂起。太短的话，每次弹窗都要断开、重新排队
_PARK_AFTER_S = 120.0


class ApprovalFactory(Protocol):
    def __call__(self, run_id: UUID) -> ApprovalPort: ...


def _awaiting_sync(
    sessionmaker: async_sessionmaker[AsyncSession], run_id: UUID
) -> Callable[[], Awaitable[None]]:
    """在线等待期间 run 标 awaiting_user（状态仍是 running）。

    ★ 每次都按「这个 run 还有没有待决的审批」重算，不跟着单次请求翻转：同一轮里可能同时
      挂着两个请求，答完一个时另一个还在等。
    """
    from ..repositories.run_record import RunRecordRepository

    async def sync() -> None:
        async with sessionmaker() as session:
            waiting = bool(await ApprovalService(session).pending(run_id))
            await RunRecordRepository(session).set_awaiting_user(run_id, waiting=waiting)
            await session.commit()

    return sync


class CliRuntime:
    """进程级构造一次；每轮变化的东西全在 run_turn 的参数里。"""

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
        """pods：会话 Pod；devices：使用者自己的电脑（DeviceSessions，没部署设备网关时为 None）。"""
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
        transcript: Any = None,
    ) -> AsyncGenerator[TraceEvent]:
        events = EventFactory(
            run_id, self._clock, start_seq=segment.start_seq, base_depth=segment.base_depth
        )
        spec = segment.spec
        cli = spec.cli
        yield events.make(
            EventType.RUN_STARTED,
            {
                "agent_slug": spec.slug,
                "agent_name": spec.name,
                "model": cli.cli_type if cli else "",
                "effort": None,
                "thinking": "none",
                "tools": sorted(spec.tool_names),
                # 审计：这一轮按什么权限模式要求 CLI（实际生效的见 agent.mode 事件）
                **(
                    {"permission_mode": ModeMapping.platform_mode(cli, segment.approval_mode)}
                    if cli
                    else {}
                ),
            },
        )
        if cli is None:
            yield events.make(*failed("invalid_spec", "acp agent 缺少 cli 配置"))
            return
        try:
            caps = await self._capabilities.resolve(segment, redis)
        except CapabilityUnavailable as exc:
            logger.warning("run %s 的 CLI 能力装不上：%s", run_id, exc)
            yield events.make(*failed(CapabilityUnavailable.kind, exc.user_message))
            return
        for kind, data in caps.notices:
            yield events.make(kind, data)
        caps.permission_mode = ModeMapping.platform_mode(cli, segment.approval_mode)
        try:
            access = await self._hosts.ensure(segment.thread, cli, caps)
        except HostUnavailable as exc:
            # 电脑不在线、没有默认设备……用户自己能处理：原因原样告诉他
            logger.info("run %s 的运行位置用不了：%s", run_id, exc)
            yield events.make(*failed(exc.kind, str(exc)))
            return
        except Exception as exc:
            # 沙箱服务、集群的故障：用户处理不了，原文只进日志
            logger.warning("run %s 的会话 Pod 不可用：%s", run_id, exc)
            yield events.make(*failed("pod_unavailable", SYSTEM_BUSY))
            return

        turn_id = str(run_id)
        #: 权限转发产出的事件（approval.required、tool.failed）和 bridge 的通知走同一个队列，
        #: 按到达顺序处理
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
        )

        #: 平台工具留给界面的结果（图表）：不回给 CLI，翻 tool.completed 时按调用 id 补上
        platform = PlatformToolResults()
        chart = self._chart_context(segment, run_id)

        def on_note(method: str, params: Any) -> None:
            if method == methods.PERMISSION_WITHDRAW and isinstance(params, dict):
                desk.withdraw(params.get("askId"), str(params.get("reason", "")))
            queue.put_nowait(("note", method, params))

        async def on_request(method: str, params: Any) -> Any:
            if method == methods.PERMISSION_ASK and isinstance(params, dict):
                if params.get("turnId") != turn_id:
                    return {"reject": True}  # 不属于本轮（上一轮遗留的询问）：没有人会看到它
                return await desk.ask(PermissionAsk.of(params))
            if method == methods.TOOL_CALL and isinstance(params, dict):
                # 平台工具（bridge 本机 MCP 上的 request_takeover、render_chart）
                if params.get("turnId") != turn_id:
                    return {"content": "这次调用不属于进行中的一轮", "isError": True}
                if params.get("name") == RENDER_CHART and chart is not None:
                    result = await self._charts.call_online(params, chart)
                    if result.artifact is not None:
                        platform.keep(
                            str(params.get("callId") or "") or None,
                            RENDER_CHART,
                            params.get("arguments"),
                            result.artifact,
                        )
                    return result.wire()
                # 请人接管浏览器：在线等人处理
                return await desk.call_tool(params)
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
                # 轮末异步刷新这个人存过的站点的登录态（不拖慢这一轮）
                refresh_in_background(self._settings, segment.thread)

    # ------------------------------------------------------------------ 一轮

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
        """resolved：平台这边解析出的能力（重连时交给 CliHost）；access.caps：CLI 看到的。"""
        assert segment.spec.cli is not None
        cli = segment.spec.cli
        caps = access.caps
        turn_id = str(run_id)
        #: 只用于解读结果的措辞：一轮不设截止，bridge 不会因时间结束它
        timeout = float(segment.spec.limits.timeout_s)
        #: 上一段等人时挂起了：这一轮还在 Pod 里，接回去就行，不能再开一次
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

        # 工具输出先打码再翻译（这一轮写进 Pod 的 SSH 私钥）：CLI 自己发给模型的那一份平台改不了，
        # 只能保证平台里的记录不留私钥
        translator = CliUpdateTranslator(
            redact=resolved.credentials.redactor() if resolved.credentials is not None else None,
            platform=platform,
            clock=self._clock,
            spoke=segment.resume,
        )
        # CLI 读了 /skills/<slug>/SKILL.md → skill.loaded（与 native 同一份规则）
        skills = SkillLoadTracker(segment.spec.skills)
        cancel_sent = False

        async def reach() -> HostAccess:
            # 断线重连时 Pod 可能被重建：下发同一份模型接入。本机 CLI 重新查在线、重新登记
            # （电脑不在线就抛错，重连接着等）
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
                event = events.make(item[1], item[2])
                if event.type is EventType.TOOL_FAILED:
                    translator.answer.note_failed(event.data)
                yield event
                continue
            if item is not None:
                _, method, params = item
                if not link.inbox.accept(params):
                    continue
                intents, outcome = await self._on_note(method, params, link, turn_id, translator)
                for kind, data in intents:
                    event = events.make(kind, data)
                    if event.type is EventType.TOOL_FAILED:
                        translator.answer.note_failed(event.data)
                    yield event
                    for extra_kind, extra in skills.observe(event.type, event.data):
                        yield events.make(extra_kind, extra)
                if outcome is not None:
                    for kind, data in outcome.terminal_events(translator, timeout):
                        yield events.make(kind, data)
                    await link.acknowledge(force=True)
                    return
                await link.acknowledge()
                continue

            await link.acknowledge()
            if link.closed and queue.empty():
                # ★ 断线不等于这一轮结束：bridge 那边照常进行。重连并 attach，补全事件流
                try:
                    reattached = await link.reconnect(reach, cancelled)
                except TurnAbort as abort:
                    yield events.make(*abort.intent)
                    return
                if not reattached:
                    # 断线期间用户取消了：以取消收尾。bridge 上那一轮由下一轮的 turn.start
                    # （TURN_BUSY → 先取消它）收掉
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
        """勾了图表：这一轮的出图环境。

        会话 Pod 的 CLI 写在 /data 下的文件就在会话工作区里，平台直接读（直连对象存储）；
        本机 CLI 的文件在使用者电脑上，读不到。
        """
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
        """一条 bridge 的通知 → (事件意图, 本轮的结果或 None)。"""
        if method == methods.AGENT_UPDATE:
            # 只翻译本轮的；replay（server 没要历史）与 stray 不进事件流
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
                            {"reason": "CLI 进程重启后未能恢复会话 —— 之前的上下文不在了"},
                        )
                    ], None
            return [], None
        if method == methods.SESSION_ENDED:
            cause = str(params.get("cause", ""))
            return [], TurnOutcome.session_ended(cause)
        return [], None


def _text_of(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(str(block.get("text", "")) for block in content if isinstance(block, dict))
    return str(content)
