from __future__ import annotations

import asyncio
import contextlib
import logging
from collections import deque
from dataclasses import dataclass

from atlas_host import FailCause
from atlas_jsonrpc import ChannelClosed

from ..clock import Clock
from ..errors import AgentUnavailable, BridgeError
from .client import AcpClient, Negotiated
from .ports import CliEvents
from .process import CliLaunch, CliProcess, OversizeLine

__all__ = ["DEFAULT_POLICY", "CliSupervisor", "RestartPolicy"]

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class RestartPolicy:
    max_restarts: int = 3
    window_s: float = 600
    backoff_s: tuple[float, ...] = (1, 5, 30)


DEFAULT_POLICY = RestartPolicy()


class CliSupervisor:
    def __init__(
        self,
        launch: CliLaunch,
        clock: Clock,
        *,
        policy: RestartPolicy = DEFAULT_POLICY,
        boot_timeout_s: float = 60,
        kill_grace_s: float = 5,
        client_version: str = "2.0.0",
    ) -> None:
        self._launch = launch
        self._clock = clock
        self._policy = policy
        self._boot_timeout_s = boot_timeout_s
        self._kill_grace_s = kill_grace_s
        self._client_version = client_version

        self._events: CliEvents | None = None
        self._proc: CliProcess | None = None
        self._client: AcpClient | None = None
        self._negotiated: Negotiated | None = None
        self._watch: asyncio.Task[None] | None = None
        self._live = False
        self._stopping = False
        self._starts: deque[float] = deque()
        self.restarts = 0

    def bind(self, events: CliEvents) -> None:
        self._events = events

    @property
    def client(self) -> AcpClient:
        assert self._client is not None, "agent 尚未启动"
        return self._client

    @property
    def negotiated(self) -> Negotiated:
        assert self._negotiated is not None, "agent 尚未完成握手"
        return self._negotiated

    @property
    def pid(self) -> int | None:
        return self._proc.pid if self._proc is not None else None

    async def boot(self) -> Negotiated:
        first = not self._starts
        while True:
            if not first:
                await self._throttle()
            first = False
            try:
                return await self._start()
            except (BridgeError, ChannelClosed, OSError, TimeoutError) as exc:
                logger.warning("agent 启动失败：%s", exc)
                await self._stop_current()

    async def restart(self, cause: str) -> Negotiated:
        logger.warning("重启 agent：%s", cause)
        await self._stop_current()
        self.restarts += 1
        await self._throttle()
        while True:
            try:
                return await self._start()
            except (BridgeError, ChannelClosed, OSError, TimeoutError) as exc:
                logger.warning("agent 重启失败：%s", exc)
                await self._stop_current()
                await self._throttle()

    async def shutdown(self) -> None:
        self._stopping = True
        await self._stop_current()

    async def _throttle(self) -> None:
        if self._stopping:
            raise AgentUnavailable("shutdown")
        now = self._clock.now()
        while self._starts and now - self._starts[0] >= self._policy.window_s:
            self._starts.popleft()
        restarts_in_window = max(len(self._starts) - 1, 0)
        if restarts_in_window >= self._policy.max_restarts:
            raise AgentUnavailable("agent_crash_loop")
        backoff = self._policy.backoff_s
        await asyncio.sleep(backoff[min(restarts_in_window, len(backoff) - 1)])
        if self._stopping:
            raise AgentUnavailable("shutdown")

    async def _start(self) -> Negotiated:
        assert self._events is not None, "先 bind 再 boot"
        self._starts.append(self._clock.now())
        proc = CliProcess(self._launch, on_oversize=self._on_oversize, on_stderr=self._on_stderr)
        await proc.start()
        client = AcpClient(
            proc,
            on_update=self._events.on_update,
            on_permission=self._events.on_permission_request,
            client_version=self._client_version,
        )
        self._proc, self._client = proc, client
        self._watch = asyncio.create_task(self._watch_exit(proc, client), name="agent-watch")
        self._negotiated = await client.initialize(timeout=self._boot_timeout_s)
        if self._stopping:
            raise AgentUnavailable("shutdown")
        self._live = True
        logger.info("agent 已就绪（pid %s）", proc.pid)
        return self._negotiated

    async def _stop_current(self) -> None:
        self._live = False
        proc, watch = self._proc, self._watch
        if proc is None:
            return
        with contextlib.suppress(RuntimeError, ProcessLookupError):
            await proc.terminate(self._kill_grace_s)
        if watch is not None:
            with contextlib.suppress(asyncio.CancelledError):
                await watch

    async def _watch_exit(self, proc: CliProcess, client: AcpClient) -> None:
        await client.run()
        code = await proc.terminate(self._kill_grace_s)
        if proc is not self._proc or not self._live:
            return
        self._live = False
        logger.warning("agent 意外退出（退出码 %s）", code)
        assert self._events is not None
        self._events.on_cli_lost(FailCause.AGENT_EXITED)

    @staticmethod
    def _on_stderr(line: str) -> None:
        logger.info("agent stderr: %s", line)

    @staticmethod
    def _on_oversize(oversize: OversizeLine) -> None:
        logger.warning(
            "agent 输出了一行 %d 字节的消息，超过上限，已跳过；开头：%r",
            oversize.size,
            oversize.head[:120],
        )
