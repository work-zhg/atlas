from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import signal
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path

from atlas_jsonrpc import ChannelClosed

__all__ = ["CliLaunch", "CliProcess", "OversizeLine"]

logger = logging.getLogger(__name__)

_NEWLINE = b"\n"
_PREVIEW_BYTES = 512


@dataclass(frozen=True, slots=True)
class CliLaunch:
    argv: tuple[str, ...]
    cwd: Path
    env: Mapping[str, str] = field(default_factory=dict)
    user: int | str | None = None
    group: int | str | None = None
    oom_score_adj: int | None = 900
    max_line_bytes: int = 32 * 1024 * 1024
    stderr_line_bytes: int = 2048


@dataclass(frozen=True, slots=True)
class OversizeLine:
    size: int
    head: bytes


class CliProcess:
    def __init__(
        self,
        launch: CliLaunch,
        *,
        on_oversize: Callable[[OversizeLine], None] | None = None,
        on_stderr: Callable[[str], None] | None = None,
    ) -> None:
        self._launch = launch
        self._on_oversize = on_oversize
        self._on_stderr = on_stderr or (lambda line: logger.info("agent stderr: %s", line))
        self._proc: asyncio.subprocess.Process | None = None
        self._stderr_task: asyncio.Task[None] | None = None
        self._write_lock = asyncio.Lock()

    @property
    def pid(self) -> int | None:
        return self._proc.pid if self._proc else None

    @property
    def returncode(self) -> int | None:
        return self._proc.returncode if self._proc else None

    async def start(self) -> None:
        if self._proc is not None:
            raise RuntimeError("agent 进程已经启动过")
        launch = self._launch
        self._proc = await asyncio.create_subprocess_exec(
            *launch.argv,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=launch.cwd,
            env=dict(launch.env),
            limit=launch.max_line_bytes,
            start_new_session=True,
            user=launch.user,
            group=launch.group,
        )
        self._set_oom_score_adj()
        self._stderr_task = asyncio.create_task(self._drain_stderr(), name="agent-stderr")

    async def wait(self) -> int:
        proc = self._require()
        code = await proc.wait()
        if self._stderr_task is not None:
            with contextlib.suppress(asyncio.CancelledError):
                await self._stderr_task
        return code

    async def terminate(self, grace: float) -> int:
        proc = self._require()
        if proc.returncode is None:
            self._signal_group(signal.SIGTERM)
            try:
                await asyncio.wait_for(proc.wait(), grace)
            except TimeoutError:
                logger.warning("agent 在 %gs 内未响应 SIGTERM，强制终止", grace)
                self._signal_group(signal.SIGKILL)
        self._signal_group(signal.SIGKILL)
        return await self.wait()

    async def send(self, text: str) -> None:
        proc = self._require()
        if proc.stdin is None or proc.returncode is not None:
            raise ChannelClosed("agent 进程已退出")
        async with self._write_lock:
            try:
                proc.stdin.write(text.encode() + _NEWLINE)
                await proc.stdin.drain()
            except (BrokenPipeError, ConnectionResetError) as exc:
                raise ChannelClosed("agent 的 stdin 已关闭") from exc

    async def receive(self) -> str | None:
        proc = self._require()
        assert proc.stdout is not None
        while True:
            line = await self._read_line(proc.stdout, self._report_stdout_oversize)
            if line is None:
                return None
            text = line.rstrip(b"\r\n")
            if text:
                return text.decode("utf-8", errors="replace")

    def _require(self) -> asyncio.subprocess.Process:
        if self._proc is None:
            raise RuntimeError("agent 进程尚未启动")
        return self._proc

    async def _read_line(
        self, stream: asyncio.StreamReader, on_oversize: Callable[[OversizeLine], None]
    ) -> bytes | None:
        while True:
            try:
                return await stream.readuntil(_NEWLINE)
            except asyncio.IncompleteReadError as exc:
                return exc.partial or None
            except asyncio.LimitOverrunError as exc:
                on_oversize(await self._skip_oversize(stream, exc.consumed))

    def _report_stdout_oversize(self, oversize: OversizeLine) -> None:
        if self._on_oversize is not None:
            self._on_oversize(oversize)
        else:
            logger.warning("agent 输出了一行 %d 字节的消息，超过上限，已跳过", oversize.size)

    @staticmethod
    def _report_stderr_oversize(oversize: OversizeLine) -> None:
        logger.warning("agent 的 stderr 输出了一行 %d 字节的日志，已跳过", oversize.size)

    async def _skip_oversize(self, stream: asyncio.StreamReader, consumed: int) -> OversizeLine:
        chunk = await stream.readexactly(consumed)
        head, size = chunk[:_PREVIEW_BYTES], len(chunk)
        while True:
            try:
                rest = await stream.readuntil(_NEWLINE)
                return OversizeLine(size + len(rest), head)
            except asyncio.LimitOverrunError as exc:
                size += len(await stream.readexactly(exc.consumed))
            except asyncio.IncompleteReadError as exc:
                return OversizeLine(size + len(exc.partial), head)

    async def _drain_stderr(self) -> None:
        proc = self._require()
        assert proc.stderr is not None
        limit = self._launch.stderr_line_bytes
        while True:
            line = await self._read_line(proc.stderr, self._report_stderr_oversize)
            if line is None:
                return
            text = line.rstrip(b"\r\n")[:limit].decode("utf-8", errors="replace")
            if text:
                self._on_stderr(text)

    def _signal_group(self, sig: signal.Signals) -> None:
        proc = self._proc
        if proc is None:
            return
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.killpg(proc.pid, sig)

    def _set_oom_score_adj(self) -> None:
        adj = self._launch.oom_score_adj
        if adj is None or self._proc is None:
            return
        path = Path(f"/proc/{self._proc.pid}/oom_score_adj")
        try:
            path.write_text(str(adj))
        except FileNotFoundError:
            pass
        except OSError:
            logger.warning("无法设置 agent 的 oom_score_adj", exc_info=True)
