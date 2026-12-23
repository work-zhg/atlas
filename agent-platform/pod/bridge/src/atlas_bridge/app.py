"""BridgeApp：装配全部组件，按启动顺序运行（代码设计 §6.3）。

1. 读配置、读 token 文件、生成 bridge 实例 id
2. 启动 UpstreamServer（此时 /readyz 返回 503）
3. SessionHost.boot()：拉起 agent、完成 initialize（预热）
4. 进入 IDLE，/readyz 返回 200
5. 等待，直到会话结束或收到 SIGTERM：
     · 会话结束（session.close、session.ended，不论原因）→ 把剩下的消息发完、以 4410 关闭连接，
       退出进程。Pod 的重启策略是 Never：进程退出 Pod 就进终态，下一轮确保 Pod 时通用供给退役它、
       重建一个，CLI 从持久化的 HOME 接着跑（c4-model/agent/bridge/code-bridge-session.html）
     · SIGTERM → 排空：当前一轮以 pod_terminating 取消、结束状态送出，再关闭 CLI，然后同上退出
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import secrets
import signal
from importlib.metadata import PackageNotFoundError, version

from atlas_host import BridgeInfo, CloseCode

from .cli.process import CliLaunch
from .cli.supervisor import CliSupervisor
from .clock import SystemClock
from .config import BridgeConfig
from .errors import AgentUnavailable
from .session.host import SessionHost
from .tools.mcp import PlatformMcp
from .upstream.outbox import Outbox
from .upstream.server import UpstreamServer

__all__ = ["BridgeApp", "cli_env"]

logger = logging.getLogger(__name__)


#: CLI（Claude Code）调 MCP 工具的两个时限放开：平台工具 request_takeover 一直等到人交还，不设期限。
#: Claude Code 2.1 的 HTTP 型 MCP 默认请求 60 秒超时、5 分钟没动静就断。CLI 真卡住时由这一轮的静默
#: 计时兜底（等人处理期间暂停）
UNLIMITED_MCP_TOOLS = {"MCP_TOOL_TIMEOUT": "2147483647", "CLAUDE_CODE_MCP_TOOL_IDLE_TIMEOUT": "0"}


def cli_env(config: BridgeConfig, environ: dict[str, str]) -> dict[str, str]:
    """交给 CLI 的环境：白名单里的，再加上放开 MCP 工具时限的两个。"""
    return {**config.agent_env(environ), **UNLIMITED_MCP_TOOLS}


def _version() -> str:
    try:
        return version("atlas-bridge")
    except PackageNotFoundError:
        return "0.0.0"


class BridgeApp:
    def __init__(self, config: BridgeConfig) -> None:
        self.config = config
        self.instance = f"b-{secrets.token_hex(6)}"
        clock = SystemClock()
        launch = CliLaunch(
            argv=config.agent_cmd,
            cwd=config.workspace,
            env=cli_env(config, dict(os.environ)),
            user=config.agent_uid,
            group=config.agent_gid,
            oom_score_adj=config.agent_oom_score_adj,
            max_line_bytes=config.max_message_bytes,
        )
        self.agent = CliSupervisor(
            launch,
            clock,
            boot_timeout_s=config.boot_timeout_s,
            kill_grace_s=config.kill_grace_s,
            client_version=_version(),
        )
        self.outbox = Outbox(max_bytes=config.outbox_bytes)
        self.platform = PlatformMcp(
            lambda: self.host.platform_tools,
            lambda name, args, call_id: self.host.call_platform_tool(name, args, call_id),
            version=_version(),
        )
        self.host = SessionHost(
            self.agent,
            self.outbox,
            clock,
            bridge=BridgeInfo(version=_version(), instance=self.instance),
            workspace=str(config.workspace),
            open_timeout_s=config.open_timeout_s,
            request_timeout_s=config.acp_request_timeout_s,
            cancel_grace_s=config.cancel_grace_s,
            ledger_size=config.ledger_size,
            max_pending_asks=config.max_pending_asks,
            platform_entry=self.platform.entry,
        )
        self.server = UpstreamServer(
            self.host,
            self.outbox,
            token=config.read_token(),
            session_id=config.session_id,
            listen_host=config.listen_host,
            listen_port=config.listen_port,
            max_message_bytes=config.max_message_bytes,
        )
        self.started = asyncio.Event()
        self._stop = asyncio.Event()

    def stop(self) -> None:
        """请求退出（与 SIGTERM 相同）。"""
        self._stop.set()

    async def run(self) -> int:
        """运行到会话结束或收到终止信号。返回进程退出码。"""
        stop = self._stop
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGTERM, signal.SIGINT):
            with contextlib.suppress(NotImplementedError, RuntimeError):
                loop.add_signal_handler(sig, stop.set)

        await self.platform.start()
        await self.server.start()
        pump = asyncio.create_task(self.outbox.pump(), name="outbox-pump")
        watchdog = asyncio.create_task(self._watch_outbox(), name="outbox-watchdog")
        logger.info("bridge %s 启动，会话 %s", self.instance, self.config.session_id)
        self.started.set()
        try:
            try:
                await self.host.boot()
            except AgentUnavailable as exc:
                logger.error("agent 预热失败：%s", exc)
                return 1

            ended = asyncio.create_task(self.host.ended.wait())
            stopping = asyncio.create_task(stop.wait())
            await asyncio.wait({ended, stopping}, return_when=asyncio.FIRST_COMPLETED)
            stopping.cancel()
            if not self.host.ended.is_set():
                logger.info("收到终止信号，排空后退出")
                await self.host.drain()
            # ★ 会话结束就退出进程：留着的话 /readyz 仍回 200，下一轮连上就被 4410 关掉，
            #   闲置回收之前每一轮都失败。退出前把剩下的消息（结束状态）发完，再以 4410 关闭
            await self.server.close_current_after_drain(CloseCode.SESSION_GONE, "session ended")
            if self.host.end_cause is not None:
                # bridge 自己结束的（CLI 起不来、反复崩溃）：以非零退出，Pod 的终态如实显示失败
                logger.error("会话因 %s 结束，bridge 退出", self.host.end_cause)
                return 1
            logger.info("会话已结束，bridge 退出")
            return 0
        finally:
            await self.agent.shutdown()
            await self.server.stop(CloseCode.GOING_AWAY, "bridge stopping")
            await self.platform.stop()
            for task in (pump, watchdog):
                task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await task

    async def _watch_outbox(self) -> None:
        """缓冲持续满：判定上游不健康，以 1011 断开，转入断线处理（淘汰旧数据、等重连）。

        背压未必能让 agent 慢下来（Node 写管道不阻塞，积压只是挪到 agent 的内存里），
        所以需要这条兜底（§6.6）。
        """
        limit = self.config.outbox_full_limit_s
        while True:
            await asyncio.sleep(1.0)
            if self.outbox.capacity.full_for() > limit:
                logger.warning("发送缓冲持续满超过 %gs，断开上游连接", limit)
                await self.server.close_current(CloseCode.INTERNAL_ERROR, "outbox full")
