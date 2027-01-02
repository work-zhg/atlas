from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any
from uuid import UUID

import httpx
from atlas_engine.contracts import ExecuteResponse, SandboxUnavailable
from atlas_engine.contracts.capability import STAGE_SANDBOX
from atlas_engine.contracts.spec import SandboxProfile, SandboxSpec
from atlas_engine.runtime import stage

from ...i18n import t
from ...telemetry import tracer
from ..base.execution.ports import SandboxExec
from ..base.execution.values import (
    CommandGone,
    CommandSpec,
    ExecdRejected,
    ExecdUnreachable,
    LogChunk,
    ResourceUsage,
    SandboxGone,
    SubmitUnknown,
)
from ..base.network.egress import CredentialProxyOff, EgressControl, EgressError
from ..native import NativeSandboxService, WorkspaceRef
from ..provisioning.model import SandboxRef

if TYPE_CHECKING:
    from atlas_engine.contracts.sandbox import Begin
    from atlas_redis import RedisClient
    from opentelemetry.trace import Span

    from ...credentials.delivery import TurnCredentials

__all__ = [
    "CommandExecution",
    "OutputBuffer",
    "PollingPolicy",
    "SandboxNotRunning",
    "SandboxProfileDenied",
    "SeenSandboxes",
    "ShellSandbox",
    "StallDetector",
    "exec_in_running",
]

logger = logging.getLogger(__name__)

_BACKGROUND: set[asyncio.Task[Any]] = set()
REBUILT = (
    "[沙箱环境已重建：/data 下的文件（工作区、技能）仍在；"
    "安装的软件包、HOME 与 /repos 里的内容、后台进程已丢失]\n"
)
_GONE = (
    "命令执行期间沙箱重启（可能内存不足或被回收），命令已中断、结果丢失。现在是新的环境："
    "装过的软件、临时文件都不在了；工作区里已经写入的文件仍在"
)
_SUBMIT_UNKNOWN = (
    "提交命令时连接中断：命令可能已经开始执行，结果未知；可以先检查工作区的状态再决定是否重试"
)
_CONFIRM_RUNNING_S = 60.0
_STOP_GRACE_S = 10.0
_SUBMIT_GRACE_S = 15.0


class SandboxNotRunning(RuntimeError):
    pass


class SandboxProfileDenied(RuntimeError):
    pass


class SeenSandboxes:
    _TTL_S = 24 * 3600

    def __init__(self, redis: RedisClient, *, prefix: str = "atlas:exec") -> None:
        self._r = redis
        self._prefix = prefix

    async def remember(self, ws: WorkspaceRef, sandbox_uuid: UUID) -> UUID | None:
        key = f"{self._prefix}:seen:{ws.root_thread_uuid}"
        previous = await self._r.getset(key, str(sandbox_uuid))
        await self._r.expire(key, self._TTL_S)
        if isinstance(previous, bytes):
            previous = previous.decode()
        return UUID(previous) if previous else None


@dataclass(frozen=True)
class PollingPolicy:
    min_s: float = 0.3
    max_s: float = 2.0
    reconnect_max_s: float = 30.0

    def next_poll(self, current: float, had_output: bool) -> float:
        return self.min_s if had_output else min(current * 2, self.max_s)

    def reconnect_delay(self, attempt: int) -> float:
        return float(min(2 ** (attempt - 1), self.reconnect_max_s))


class StallDetector:
    SAMPLE_S = 15.0

    def __init__(self, idle_s: float | None, cpu_pct: float) -> None:
        self._idle_s = idle_s
        self._cpu_pct = cpu_pct
        self._quiet_since = time.monotonic()
        self._samples: list[float] = []
        self._next_sample = 0.0

    def observe(self, had_output: bool, now: float) -> None:
        if had_output:
            self._quiet_since, self._samples = now, []

    def quiet_for(self, now: float) -> float:
        return now - self._quiet_since

    def due(self, now: float) -> bool:
        if not self._idle_s or self.quiet_for(now) < self._idle_s or now < self._next_sample:
            return False
        self._next_sample = now + self.SAMPLE_S
        return True

    def judge(self, usage: ResourceUsage | None, now: float) -> bool:
        if usage is None or not usage.per_sandbox():
            return False
        self._samples.append(usage.cpu_pct)
        if usage.cpu_pct >= self._cpu_pct:
            self._samples.clear()
            return False
        return (
            len(self._samples) >= 2 and self.quiet_for(now) >= (self._idle_s or 0) + self.SAMPLE_S
        )


@dataclass
class OutputBuffer:
    limit: int
    head: bytearray = field(default_factory=bytearray)
    tail: bytearray = field(default_factory=bytearray)
    total: int = 0

    def add(self, chunk: bytes) -> None:
        if not chunk:
            return
        self.total += len(chunk)
        room = self.limit // 2 - len(self.head)
        if room > 0:
            self.head += chunk[:room]
            chunk = chunk[room:]
        if chunk:
            self.tail = (self.tail + chunk)[-(self.limit - self.limit // 2) :]

    def text(self) -> tuple[str, bool]:
        kept = len(self.head) + len(self.tail)
        head = bytes(self.head).decode(errors="replace")
        tail = bytes(self.tail).decode(errors="replace")
        if self.total <= kept:
            return head + tail, False
        return f"{head}\n…（省略中间 {self.total - kept} 字节）…\n{tail}", True


@dataclass
class CommandExecution:
    sandbox_uuid: UUID
    cmd_id: str
    out: OutputBuffer
    cursor: int = 0
    notes: list[str] = field(default_factory=list)

    def advance(self, chunk: LogChunk) -> bool:
        self.out.add(chunk.data)
        self.cursor = chunk.cursor
        return bool(chunk.data)

    def result(
        self, exit_code: int | None, notice: str = "", *, stopped: bool = False
    ) -> ExecuteResponse:
        text, truncated = self.out.text()
        if self.notes:
            text += "\n" + "\n".join(f"[{n}]" for n in self.notes)
        return ExecuteResponse(
            output=notice + text,
            exit_code=exit_code,
            truncated=truncated,
            rebuilt=bool(notice),
            stopped=stopped,
        )


class _Gone(Exception):
    pass


class ShellSandbox:
    def __init__(
        self,
        *,
        native: NativeSandboxService,
        exec: SandboxExec,
        seen: SeenSandboxes,
        ws: WorkspaceRef,
        spec: SandboxSpec,
        polling: PollingPolicy | None = None,
        output_limit: int = 100_000,
        idle_s: float | None = None,
        stall_cpu_pct: float = 2.0,
        existing_only: bool = False,
        env: Mapping[str, str] | None = None,
        credentials: TurnCredentials | None = None,
        egress: EgressControl | None = None,
    ) -> None:
        self._native = native
        self._exec = exec
        self._seen = seen
        self._ws = ws
        self._spec = spec
        self._poll = polling or PollingPolicy()
        self._limit = output_limit
        self._idle_s = idle_s
        self._stall_pct = stall_cpu_pct
        self._existing_only = existing_only
        self._env = dict(env or {})
        self._creds = credentials
        self._egress = egress
        self._workdir_ready: UUID | None = None
        self._creds_ready: UUID | None = None
        self._announced = existing_only

    @property
    def id(self) -> str:
        return f"sbx:{self._ws.root_thread_uuid}"

    @property
    def workdir(self) -> str:
        return self._ws.layout().workdir

    async def aexecute(
        self,
        command: str,
        *,
        timeout: int | None = None,
        cwd: str | None = None,
        begin: Begin | None = None,
        stop: asyncio.Event | None = None,
    ) -> ExecuteResponse:
        with tracer().start_as_current_span("sandbox.exec") as span:
            span.set_attribute("atlas.sandbox.workspace", str(self._ws.root_thread_uuid))
            ref = await self._started()
            notice = await self._notice(ref)
            if cwd is None:
                await self._prepare_workdir(ref)
            await self._put_credentials(ref)
            ex = await self._submit(ref, command, cwd or self.workdir, timeout, begin)
            return await self._outcome(ex, span, notice=notice, stop=stop, kept=begin is not None)

    async def aattach(
        self, mark: Mapping[str, Any], *, stop: asyncio.Event | None = None
    ) -> ExecuteResponse:
        with tracer().start_as_current_span("sandbox.attach") as span:
            span.set_attribute("atlas.sandbox.workspace", str(self._ws.root_thread_uuid))
            cmd_id = mark.get("cmd")
            if not cmd_id:
                raise SandboxUnavailable(_SUBMIT_UNKNOWN, kind="result_unknown")
            ref = await self._started()
            if str(ref.sandbox_uuid) != str(mark.get("sandbox")):
                raise SandboxUnavailable(_GONE, kind="lost")
            logger.info("命令 %s 之前提交过，接上，不重跑", cmd_id)
            ex = CommandExecution(ref.sandbox_uuid, str(cmd_id), OutputBuffer(self._limit))
            return await self._outcome(ex, span, stop=stop, kept=True)

    async def _outcome(
        self,
        ex: CommandExecution,
        span: Span,
        *,
        stop: asyncio.Event | None,
        kept: bool,
        notice: str = "",
    ) -> ExecuteResponse:
        started = time.monotonic()
        span.set_attribute("atlas.sandbox.uuid", str(ex.sandbox_uuid))
        span.set_attribute("atlas.sandbox.cmd_id", ex.cmd_id)
        try:
            exit_code = await self._follow(ex, stop)
        except _Gone as exc:
            raise SandboxUnavailable(_GONE, kind="lost") from exc
        except asyncio.CancelledError:
            if not kept:
                _in_background(self._interrupt(ex))
            raise
        span.set_attribute("atlas.sandbox.exit_code", -1 if exit_code is None else exit_code)
        span.set_attribute("atlas.sandbox.duration_ms", int((time.monotonic() - started) * 1000))
        span.set_attribute("atlas.sandbox.output_bytes", ex.out.total)
        return ex.result(exit_code, notice, stopped=stop is not None and stop.is_set())

    async def _started(self) -> SandboxRef:
        if self._announced:
            return await self._ensure()
        self._announced = True
        with stage(STAGE_SANDBOX):
            return await self._ensure()

    async def _ensure(self) -> SandboxRef:
        with tracer().start_as_current_span("sandbox.ensure"):
            if self._existing_only:
                ref = await self._native.current(self._ws)
                if ref is None:
                    raise SandboxUnavailable("工作区没有正在运行的沙箱")
                return ref
            try:
                return await self._native.ensure(self._ws, self._spec)
            except SandboxUnavailable:
                raise
            except Exception as exc:
                raise SandboxUnavailable(f"沙箱启动失败：{exc}") from exc

    async def _prepare_workdir(self, ref: SandboxRef) -> None:
        if self._workdir_ready == ref.sandbox_uuid:
            return
        try:
            files = await self._exec.open_files(ref.sandbox_uuid)
        except (SandboxGone, ExecdUnreachable, ExecdRejected) as exc:
            raise SandboxUnavailable(f"沙箱拒绝了命令：{exc}") from exc
        try:
            await asyncio.to_thread(files.mkdir, self.workdir)
        except httpx.HTTPError as exc:
            raise SandboxUnavailable(f"在沙箱里建工作区目录失败：{exc}") from exc
        finally:
            files.close()
        self._workdir_ready = ref.sandbox_uuid

    async def _put_credentials(self, ref: SandboxRef) -> None:
        creds = self._creds
        if creds is None or self._creds_ready == ref.sandbox_uuid:
            return
        sid = ref.sandbox_uuid
        try:
            await self._exec.put_home_secrets(sid, creds.home)
            await self._exec.put_env(sid, creds.env)
        except (SandboxGone, ExecdUnreachable, ExecdRejected, httpx.HTTPError) as exc:
            raise SandboxUnavailable(f"在沙箱里写入凭据失败：{exc}") from exc
        if self._egress is not None:
            try:
                await self._egress.bind(sid, list(creds.egress))
            except CredentialProxyOff:
                logger.warning("沙箱 %s 建的时候没开凭据代理，这一轮的令牌注入不了", sid)
            except (EgressError, httpx.HTTPError) as exc:
                raise SandboxUnavailable(f"沙箱的出站代理写不进凭据：{exc}") from exc
        self._creds_ready = sid

    async def _notice(self, ref: SandboxRef) -> str:
        previous = await self._seen.remember(self._ws, ref.sandbox_uuid)
        return REBUILT if previous is not None and previous != ref.sandbox_uuid else ""

    async def _submit(
        self, ref: SandboxRef, command: str, cwd: str, timeout: int | None, begin: Begin | None
    ) -> CommandExecution:
        sandbox = str(ref.sandbox_uuid)
        if begin is not None:
            await begin({"sandbox": sandbox})
        start = asyncio.ensure_future(
            self._exec.start(
                ref.sandbox_uuid,
                CommandSpec(command, cwd=cwd, timeout_s=timeout, env=self._env),
            )
        )
        try:
            cmd_id = await asyncio.shield(start)
        except asyncio.CancelledError:
            await self._settle_submit(ref.sandbox_uuid, start, begin)
            raise
        except SubmitUnknown as exc:
            raise SandboxUnavailable(_SUBMIT_UNKNOWN, kind="result_unknown") from exc
        except (SandboxGone, ExecdUnreachable, ExecdRejected) as exc:
            raise SandboxUnavailable(f"沙箱拒绝了命令：{exc}") from exc
        if begin is not None:
            await begin({"sandbox": sandbox, "cmd": cmd_id})
        return CommandExecution(ref.sandbox_uuid, cmd_id, OutputBuffer(self._limit))

    async def _settle_submit(
        self, sandbox_uuid: UUID, start: asyncio.Future[str], begin: Begin | None
    ) -> None:
        try:
            async with asyncio.timeout(_SUBMIT_GRACE_S):
                cmd_id = await start
        except Exception:
            logger.warning("停下的时候命令正在提交，没等到它的编号", exc_info=True)
            return
        if begin is not None:
            await begin({"sandbox": str(sandbox_uuid), "cmd": cmd_id})
        else:
            _in_background(
                self._interrupt(CommandExecution(sandbox_uuid, cmd_id, OutputBuffer(self._limit)))
            )

    async def _follow(self, ex: CommandExecution, stop: asyncio.Event | None) -> int | None:
        delay, attempts = self._poll.min_s, 0
        stall = StallDetector(self._idle_s, self._stall_pct)
        sid = ex.sandbox_uuid
        next_confirm = 0.0
        give_up: float | None = None
        while True:
            if stop is not None and stop.is_set():
                if give_up is None:
                    give_up = time.monotonic() + _STOP_GRACE_S
                    await self._interrupt(ex)
                elif time.monotonic() >= give_up:
                    return None
            try:
                had_output = ex.advance(await self._exec.read(sid, ex.cmd_id, ex.cursor))
                status = await self._exec.status(sid, ex.cmd_id)
                if not status.running:
                    ex.advance(await self._exec.read(sid, ex.cmd_id, ex.cursor))
                    if status.failed_to_start():
                        ex.notes.append(f"命令没能启动：{status.error}")
                    return status.exit_code
                attempts = 0
                now = time.monotonic()
                if now >= next_confirm:
                    await self._exec.confirm_running(sid, ex.cmd_id)
                    next_confirm = now + _CONFIRM_RUNNING_S
                stall.observe(had_output, now)
                delay = self._poll.next_poll(delay, had_output)
                if stall.due(now) and stall.judge(await self._exec.usage(sid), now):
                    ex.notes.append(
                        f"命令连续 {int(stall.quiet_for(now))} 秒既无输出、也无 CPU 活动，"
                        "判定为卡死，已结束"
                    )
                    await self._exec.interrupt(sid, ex.cmd_id)
                await _pause(delay, stop if give_up is None else None)
            except (CommandGone, SandboxGone) as exc:
                raise _Gone(ex.cmd_id) from exc
            except ExecdUnreachable as exc:
                attempts += 1
                logger.info("命令 %s 的连接中断（第 %d 次）：%s", ex.cmd_id, attempts, exc)
                await _pause(
                    self._poll.reconnect_delay(attempts), stop if give_up is None else None
                )

    async def _interrupt(self, ex: CommandExecution) -> None:
        try:
            await self._exec.interrupt(ex.sandbox_uuid, ex.cmd_id)
        except Exception:
            logger.warning("打断沙箱命令 %s 失败", ex.cmd_id, exc_info=True)


async def _pause(seconds: float, stop: asyncio.Event | None) -> None:
    if stop is None:
        await asyncio.sleep(seconds)
        return
    with contextlib.suppress(TimeoutError):
        async with asyncio.timeout(seconds):
            await stop.wait()


def _in_background(work: Any) -> None:
    task = asyncio.get_running_loop().create_task(work)
    _BACKGROUND.add(task)
    task.add_done_callback(_BACKGROUND.discard)


async def exec_in_running(
    native: NativeSandboxService,
    exec: SandboxExec,
    seen: SeenSandboxes,
    ws: WorkspaceRef,
    *,
    command: str,
    profile: SandboxProfile,
    cwd: str | None = None,
    timeout: int | None = None,
    files: Sequence[tuple[str, bytes]] = (),
    output_limit: int = 100_000,
    polling: PollingPolicy | None = None,
) -> ExecuteResponse:
    ref = await native.current(ws)
    actual = await native.profile_of(ref) if ref is not None else None
    if ref is None or actual is None:
        raise SandboxNotRunning(t("sandbox.notRunning"))
    if actual != profile:
        raise SandboxProfileDenied(t("sandbox.wrongProfile", actual=actual))
    if files:
        try:
            session = await exec.open_files(ref.sandbox_uuid)
        except SandboxGone as exc:
            raise SandboxNotRunning(t("sandbox.gone")) from exc
        try:
            for path, data in files:
                await asyncio.to_thread(session.upload, path, data)
        except Exception as exc:
            raise SandboxUnavailable(f"往沙箱里写文件失败：{exc}") from exc
        finally:
            session.close()
    sandbox = ShellSandbox(
        native=native,
        exec=exec,
        seen=seen,
        ws=ws,
        spec=SandboxSpec(profile=actual),
        polling=polling,
        output_limit=output_limit,
        existing_only=True,
    )
    return await sandbox.aexecute(command, timeout=timeout, cwd=cwd)
