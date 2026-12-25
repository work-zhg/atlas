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


UNLIMITED_MCP_TOOLS = {"MCP_TOOL_TIMEOUT": "2147483647", "CLAUDE_CODE_MCP_TOOL_IDLE_TIMEOUT": "0"}


def cli_env(config: BridgeConfig, environ: dict[str, str]) -> dict[str, str]:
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
        self._stop.set()

    async def run(self) -> int:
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
            await self.server.close_current_after_drain(CloseCode.SESSION_GONE, "session ended")
            if self.host.end_cause is not None:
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
        limit = self.config.outbox_full_limit_s
        while True:
            await asyncio.sleep(1.0)
            if self.outbox.capacity.full_for() > limit:
                logger.warning("发送缓冲持续满超过 %gs，断开上游连接", limit)
                await self.server.close_current(CloseCode.INTERNAL_ERROR, "outbox full")
