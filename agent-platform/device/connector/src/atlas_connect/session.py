from __future__ import annotations

import asyncio
import builtins
import contextlib
import json
import logging
import os
import secrets
import signal
import socket
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from atlas_base.texts import localize, said
from atlas_devicelink import INTERNAL_ERROR, NORMAL, Channel, ChannelClosed
from atlas_host import SUBPROTOCOL_V1, CloseCode, methods
from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import ConnectionClosed

from .audit import AuditLog
from .config import BASE_ENV, LocalPolicy, Paths, Rejection
from .i18n import t, told
from .launch import SessionOpen

__all__ = ["BridgeSupervisor", "ProjectDir", "Rejected", "SessionHost", "Splice"]

logger = logging.getLogger(__name__)

DEVICE_REJECTED = CloseCode.DEVICE_REJECTED
SUPERSEDED = CloseCode.SUPERSEDED
SESSION_GONE = CloseCode.SESSION_GONE
SUBPROTOCOL = SUBPROTOCOL_V1
MAX_MESSAGE_BYTES = 32 * 1024 * 1024
BRIDGE_READY_TIMEOUT_S = 120.0


class Rejected(Exception):
    def __init__(self, reason: str, message: str) -> None:
        super().__init__(message)
        self.reason = reason
        self.message = message

    @classmethod
    def of(cls, rejection: Rejection) -> Rejected:
        return cls(rejection.reason, rejection.message)


class ProjectDir:
    @staticmethod
    def resolve(raw: str, policy: LocalPolicy, *, create: bool) -> Path:
        if not raw.strip():
            raise Rejected("dir_not_allowed", t("dir.missing"))
        path = Path(raw.strip()).expanduser()
        if not path.is_absolute():
            path = Path.home() / path
        real = path.resolve()
        if not policy.within_roots(real):
            roots = list(policy.allowed_roots) or t("dir.noRoots")
            raise Rejected("dir_not_allowed", t("dir.notAllowed", path=raw, roots=roots))
        if not real.exists():
            if not create:
                raise Rejected("dir_not_found", t("dir.notFound", path=raw))
            real.mkdir(parents=True, exist_ok=True)
        if not real.is_dir():
            raise Rejected("dir_not_found", t("dir.notDir", path=raw))
        return real


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@dataclass
class BridgeProcess:
    thread: str
    cli_type: str
    project: Path
    port: int
    token: str
    proc: asyncio.subprocess.Process
    log: Path
    started_at: float = field(default_factory=time.time)
    last_active: float = field(default_factory=time.monotonic)
    splices: int = 0

    def alive(self) -> bool:
        return self.proc.returncode is None

    async def stop(self, grace_s: float = 10.0) -> None:
        if not self.alive():
            return
        with contextlib.suppress(ProcessLookupError):
            self.proc.send_signal(signal.SIGTERM)
        try:
            await asyncio.wait_for(self.proc.wait(), grace_s)
        except TimeoutError:
            with contextlib.suppress(ProcessLookupError):
                self.proc.kill()
            await self.proc.wait()

    def log_tail(self, n: int = 20) -> str:
        with contextlib.suppress(OSError):
            return "\n".join(self.log.read_text(errors="replace").splitlines()[-n:])
        return ""


class BridgeStartFailed(Exception):
    pass


ExtraEnv = Callable[[SessionOpen], dict[str, str]]


class BridgeSupervisor:
    def __init__(
        self, policy: LocalPolicy, paths: Paths, *, extra_env: ExtraEnv | None = None
    ) -> None:
        self._policy = policy
        self._paths = paths
        self._extra_env = extra_env
        self._bridges: dict[str, BridgeProcess] = {}
        self._locks: dict[str, asyncio.Lock] = {}

    @property
    def running(self) -> list[BridgeProcess]:
        return [b for b in self._bridges.values() if b.alive()]

    def get(self, thread: str) -> BridgeProcess | None:
        bridge = self._bridges.get(thread)
        return bridge if bridge is not None and bridge.alive() else None

    async def ensure(self, launch: SessionOpen, project: Path) -> BridgeProcess:
        thread = launch.thread
        async with self._locks.setdefault(thread, asyncio.Lock()):
            bridge = self.get(thread)
            if bridge is not None:
                return bridge
            bridge = await self._launch(launch, project)
            self._bridges[thread] = bridge
            return bridge

    async def _launch(self, launch: SessionOpen, project: Path) -> BridgeProcess:
        thread, cli_type = launch.thread, launch.cli_type
        command = self._policy.clis[cli_type].command
        self._paths.ensure()
        token = secrets.token_urlsafe(32)
        token_file = self._paths.run / f"{thread}.token"
        fd = os.open(token_file, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(token)
        port = _free_port()
        agent_env, allow = _agent_env(launch.model_env, self._policy)
        if self._extra_env is not None:
            agent_env |= self._extra_env(launch)
        env = {k: v for k, v in os.environ.items() if k in allow}
        env |= agent_env
        env |= {
            "ATLAS_BRIDGE_SESSION_ID": thread,
            "ATLAS_BRIDGE_TOKEN_FILE": str(token_file),
            "ATLAS_BRIDGE_LISTEN_HOST": "127.0.0.1",
            "ATLAS_BRIDGE_LISTEN_PORT": str(port),
            "ATLAS_BRIDGE_AGENT_CMD": json.dumps(list(command)),
            "ATLAS_BRIDGE_WORKSPACE": str(project),
            "ATLAS_BRIDGE_AGENT_ENV_ALLOW": ",".join(sorted(allow | set(agent_env))),
            "ATLAS_BRIDGE_AGENT_UID": "",
            "ATLAS_BRIDGE_AGENT_GID": "",
            "ATLAS_BRIDGE_AGENT_OOM_SCORE_ADJ": "",
        }
        log = self._paths.run / f"{thread}.log"
        with log.open("ab") as out:
            proc = await asyncio.create_subprocess_exec(
                sys.executable,
                "-m",
                "atlas_bridge",
                cwd=str(project),
                env=env,
                stdout=out,
                stderr=out,
                start_new_session=True,
            )
        (self._paths.run / f"{thread}.pid").write_text(str(proc.pid))
        bridge = BridgeProcess(thread, cli_type, project, port, token, proc, log)
        try:
            await _await_ready(bridge)
        except BridgeStartFailed:
            await bridge.stop(grace_s=2)
            raise
        logger.info(localize(t("bridge.ready", thread=thread, pid=proc.pid, port=port)))
        return bridge

    async def stop(self, thread: str) -> bool:
        bridge = self._bridges.pop(thread, None)
        if bridge is None:
            return False
        await bridge.stop()
        _cleanup(self._paths, thread)
        return True

    async def stop_all(self) -> None:
        for thread in list(self._bridges):
            await self.stop(thread)

    async def reap_idle(self) -> list[str]:
        now, stopped = time.monotonic(), []
        for thread, bridge in list(self._bridges.items()):
            if not bridge.alive():
                self._bridges.pop(thread, None)
                _cleanup(self._paths, thread)
                continue
            if bridge.splices == 0 and now - bridge.last_active > self._policy.idle_stop_s:
                await self.stop(thread)
                stopped.append(thread)
        return stopped

    def kill_stale(self) -> None:
        if not self._paths.run.exists():
            return
        for pid_file in self._paths.run.glob("*.pid"):
            with contextlib.suppress(ValueError, ProcessLookupError, PermissionError, OSError):
                os.kill(int(pid_file.read_text().strip()), signal.SIGTERM)
            _cleanup(self._paths, pid_file.stem)


def _cleanup(paths: Paths, thread: str) -> None:
    for suffix in (".pid", ".token"):
        with contextlib.suppress(OSError):
            (paths.run / f"{thread}{suffix}").unlink()


def _agent_env(
    model_env: dict[str, Any] | None, policy: LocalPolicy
) -> tuple[dict[str, str], set[str]]:
    allow = set(BASE_ENV) | set(policy.env_allow)
    if not model_env:
        allow |= {
            "ANTHROPIC_API_KEY",
            "ANTHROPIC_AUTH_TOKEN",
            "ANTHROPIC_BASE_URL",
            "OPENAI_API_KEY",
        }
        return {}, allow
    model, small = str(model_env["model"]), str(model_env.get("small_model") or model_env["model"])
    env = {
        "ANTHROPIC_BASE_URL": str(model_env["base_url"]),
        "ANTHROPIC_AUTH_TOKEN": str(model_env["token"]),
        "ANTHROPIC_MODEL": model,
        "ANTHROPIC_SMALL_FAST_MODEL": small,
        "ANTHROPIC_DEFAULT_SONNET_MODEL": model,
        "ANTHROPIC_DEFAULT_OPUS_MODEL": model,
        "ANTHROPIC_DEFAULT_HAIKU_MODEL": small,
        "CLAUDE_CODE_SUBAGENT_MODEL": model,
    }
    if not model_env.get("prompt_cache", True):
        env["DISABLE_PROMPT_CACHING"] = "1"
    if model_env.get("headers"):
        env["ANTHROPIC_CUSTOM_HEADERS"] = "\n".join(
            f"{k}: {v}" for k, v in model_env["headers"].items()
        )
    return env, allow


async def _probe(port: int) -> tuple[int, str | None]:
    try:
        reader, writer = await asyncio.wait_for(asyncio.open_connection("127.0.0.1", port), 2)
    except (OSError, TimeoutError):
        return 0, None
    try:
        writer.write(b"GET /readyz HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n")
        await writer.drain()
        raw = await asyncio.wait_for(reader.read(4096), 2)
    except (OSError, TimeoutError):
        return 0, None
    finally:
        writer.close()
    lines = raw.decode(errors="replace").split("\r\n")
    try:
        status = int(lines[0].split()[1])
    except (IndexError, ValueError):
        return 0, None
    session = next(
        (
            line.split(":", 1)[1].strip()
            for line in lines[1:]
            if line.lower().startswith("x-session-id:")
        ),
        None,
    )
    return status, session


async def _await_ready(bridge: BridgeProcess) -> None:
    deadline = time.monotonic() + BRIDGE_READY_TIMEOUT_S
    while True:
        if not bridge.alive():
            raise BridgeStartFailed(
                t("bridge.exited", code=bridge.proc.returncode, log=bridge.log_tail())
            )
        status, session = await _probe(bridge.port)
        if status == 200 and session == bridge.thread:
            return
        if time.monotonic() > deadline:
            raise BridgeStartFailed(t("bridge.slow", log=bridge.log_tail()))
        await asyncio.sleep(0.3)


async def reject(channel: Channel, reason: str, message: str) -> None:
    notice = {
        "jsonrpc": "2.0",
        "method": methods.DEVICE_REJECTED,
        "params": {"reason": reason, **told(message)},
    }
    with contextlib.suppress(ChannelClosed):
        await channel.send(json.dumps(notice, ensure_ascii=False))
    await channel.close(DEVICE_REJECTED, localize(message)[:1000])


class Splice:
    def __init__(self, policy: LocalPolicy) -> None:
        self._policy = policy

    async def run(self, channel: Channel, bridge: BridgeProcess) -> None:
        try:
            ws = await connect(
                f"ws://127.0.0.1:{bridge.port}/host",
                additional_headers={
                    "Authorization": f"Bearer {bridge.token}",
                    "X-Session-Id": bridge.thread,
                },
                subprotocols=[SUBPROTOCOL],  # type: ignore[list-item]
                compression=None,
                max_size=MAX_MESSAGE_BYTES,
                ping_interval=None,
                proxy=None,
            )
        except Exception as exc:
            await channel.close(INTERNAL_ERROR, localize(t("bridge.unreachable", reason=exc)))
            return
        bridge.splices += 1
        rejected: list[Rejection] = []

        async def from_platform() -> None:
            async for message in channel:
                if isinstance(message, str) and (r := self._mode_check(message)) is not None:
                    rejected.append(r)
                    return
                bridge.last_active = time.monotonic()
                await ws.send(message)

        async def from_bridge() -> None:
            with contextlib.suppress(ConnectionClosed):
                async for message in ws:
                    bridge.last_active = time.monotonic()
                    await channel.send(message)

        up, down = asyncio.create_task(from_platform()), asyncio.create_task(from_bridge())
        try:
            done, _ = await asyncio.wait({up, down}, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for task in (up, down):
                task.cancel()
            await asyncio.gather(up, down, return_exceptions=True)
            bridge.splices -= 1
            bridge.last_active = time.monotonic()
        if rejected:
            await ws.close()
            await reject(channel, rejected[0].reason, rejected[0].message)
            return
        if up in done:
            await ws.close()
            return
        await self._close_like_bridge(channel, ws)

    @staticmethod
    async def _close_like_bridge(channel: Channel, ws: ClientConnection) -> None:
        code = ws.close_code
        reason = ws.close_reason or ""
        if code in (SESSION_GONE, SUPERSEDED, NORMAL):
            await channel.close(code, reason)
        else:
            await channel.close(INTERNAL_ERROR, reason or localize(t("bridge.lost")))

    def _mode_check(self, message: str) -> Rejection | None:
        try:
            obj = json.loads(message)
        except json.JSONDecodeError:
            return None
        if not isinstance(obj, dict) or obj.get("method") != "turn.start":
            return None
        params = obj.get("params") or {}
        mode = params.get("mode") if isinstance(params, dict) else None
        return self._policy.mode_rejection(mode if isinstance(mode, str) else None)


class SessionHost:
    def __init__(
        self,
        policy: LocalPolicy,
        paths: Paths,
        audit: AuditLog,
        *,
        extra_env: ExtraEnv | None = None,
    ) -> None:
        self._policy = policy
        self._audit = audit
        self.bridges = BridgeSupervisor(policy, paths, extra_env=extra_env)

    async def on_session(self, channel: Channel) -> None:
        launch = SessionOpen.of(channel.head)
        thread = launch.thread
        try:
            existing = self.bridges.get(thread)
            if existing is None:
                rejection = self._policy.check_open(launch, running=len(self.bridges.running))
                if rejection is not None:
                    raise Rejected.of(rejection)
                project = ProjectDir.resolve(
                    launch.project_dir,
                    self._policy,
                    create=launch.create_dir,
                )
                try:
                    bridge = await self.bridges.ensure(launch, project)
                except BridgeStartFailed as exc:
                    cli = self._policy.clis[launch.cli_type]
                    name, why, how = launch.cli_type, said(exc), cli.install
                    message = t("cli.failed", cli=name, reason=why)
                    if how:
                        message = t("cli.failedInstall", cli=name, reason=why, install=how)
                    raise Rejected("cli_failed", message) from exc
                self._audit.record(t("log.opened"), f"{thread}  {launch.cli_type}  {project}")
            else:
                bridge = existing
        except Rejected as exc:
            why = localize(exc.message).splitlines()[0]
            self._audit.record(t("log.refused"), f"{thread}  {why}")
            await reject(channel, exc.reason, exc.message)
            return
        with contextlib.suppress(ChannelClosed):
            await Splice(self._policy).run(channel, bridge)

    def list(self) -> list[dict[str, Any]]:
        return [
            {
                "thread": b.thread,
                "cli_type": b.cli_type,
                "project": str(b.project),
                "pid": b.proc.pid,
                "started_at": b.started_at,
                "attached": b.splices > 0,
            }
            for b in self.bridges.running
        ]

    async def stop(self, prefix: str) -> builtins.list[str]:
        matched = [b.thread for b in self.bridges.running if b.thread.startswith(prefix)]
        for thread in matched:
            await self.bridges.stop(thread)
            self._audit.record(t("log.ended"), t("log.endedHere", thread=thread))
        return matched

    async def shutdown(self) -> None:
        await self.bridges.stop_all()
