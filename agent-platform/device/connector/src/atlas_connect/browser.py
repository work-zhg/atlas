from __future__ import annotations

import asyncio
import contextlib
import importlib.metadata
import importlib.util
import json
import logging
import os
import platform
import shutil
import signal
import sys
import time
import urllib.request
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from atlas_base.context import current_locale
from atlas_base.texts import localize
from atlas_devicelink import Channel, ChannelClosed

from .audit import AuditLog
from .config import LocalPolicy, Paths, Rejection
from .i18n import t, told
from .launch import SessionOpen

__all__ = [
    "BROWSER_ENV_NAMES",
    "BrowserDesk",
    "BrowserEnv",
    "BrowserPolicy",
    "ComponentProbe",
    "DaemonLauncher",
    "IdleReaper",
    "ViewRequest",
    "ViewSplicer",
]

logger = logging.getLogger(__name__)

REQUIRED_TOOLS = ("Xvfb", "x11vnc", "xdotool", "xclip", "playwright-cli")
BROWSERS = ("chromium", "chromium-browser", "google-chrome-stable", "google-chrome")
READY_TIMEOUT_S = 60.0
BROWSER_ENV_NAMES = (
    "ATLAS_BROWSER_SESSION",
    "ATLAS_BROWSER_SCREEN",
    "ATLAS_BROWSER_DIR",
    "ATLAS_BROWSER_DISPLAY",
    "ATLAS_BROWSER_CDP_PORT",
    "ATLAS_BROWSER_SLOTS",
    "ATLAS_BROWSER_VNC_UNIX",
    "ATLAS_BROWSER_NO_SANDBOX",
    "ATLAS_BROWSER_CHROMIUM",
    "ATLAS_LOCALE",
    "ATLAS_CONNECT_SOCKET",
)

VIEW_REFUSED = 4403
VIEW_NO_SCREEN = 4404
VIEW_NO_BROWSER = 4405
VIEW_LOST = 4502


class BrowserFailed(Exception):
    def __init__(self, status: int, kind: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.kind = kind
        self.message = message

    @classmethod
    def of(cls, rejection: Rejection) -> BrowserFailed:
        return cls(403, rejection.reason, rejection.message)


@dataclass(frozen=True)
class BrowserEnv:
    paths: Paths
    policy: LocalPolicy

    @property
    def root(self) -> Path:
        return self.paths.browser

    def daemon_env(self) -> dict[str, str]:
        b = self.policy.browser
        env = {
            "ATLAS_BROWSER_DIR": str(self.root),
            "ATLAS_BROWSER_DISPLAY": b.display,
            "ATLAS_BROWSER_CDP_PORT": str(b.cdp_port),
            "ATLAS_BROWSER_SLOTS": str(b.slots),
            "ATLAS_BROWSER_VNC_UNIX": "1",
            "ATLAS_BROWSER_NO_SANDBOX": "1" if _is_root() else "0",
            "ATLAS_LOCALE": current_locale(),
        }
        if b.chromium:
            env["ATLAS_BROWSER_CHROMIUM"] = b.chromium
        return env

    def cli_env(self, session: str, screen: str) -> dict[str, str]:
        return {
            **self.daemon_env(),
            "ATLAS_BROWSER_SESSION": session,
            "ATLAS_BROWSER_SCREEN": screen,
            "ATLAS_CONNECT_SOCKET": str(self.paths.socket),
            "PATH": f"{self.paths.bin}{os.pathsep}{os.environ.get('PATH', '')}",
        }

    def process_env(self) -> dict[str, str]:
        return {**os.environ, **self.daemon_env()}


def _is_root() -> bool:
    return hasattr(os, "geteuid") and os.geteuid() == 0


class ComponentProbe:
    def __init__(self, env: BrowserEnv) -> None:
        self._env = env

    def missing(self) -> list[str]:
        if platform.system() != "Linux":
            return ["Linux / WSL"]
        out = []
        if importlib.util.find_spec("atlas_browserd") is None:
            out.append("atlas-browserd")
        out.extend(t for t in REQUIRED_TOOLS if shutil.which(t) is None)
        chromium = self._env.policy.browser.chromium
        if not any(shutil.which(b) for b in ((chromium,) if chromium else BROWSERS)):
            out.append("Chrome / Chromium")
        return out

    def report(self) -> dict[str, Any]:
        missing = self.missing()
        return {
            "installed": not missing,
            "version": _browserd_version(),
            "missing": missing,
            "running": daemon_pid(self._env.root) is not None,
            "remote_view": self._env.policy.browser.remote_view,
        }


def _browserd_version() -> str | None:
    try:
        return importlib.metadata.version("atlas-browserd")
    except importlib.metadata.PackageNotFoundError:
        return None


class BrowserPolicy:
    def __init__(self, policy: LocalPolicy, probe: ComponentProbe) -> None:
        self._policy = policy
        self._probe = probe

    def check(self, op: str) -> Rejection | None:
        if op == "status":
            return None
        if missing := self._probe.missing():
            return Rejection(
                "browser_not_installed",
                t("browser.needInstall", missing=missing),
            )
        if op in ("takeover", "view", "clipboard") and not self._policy.browser.remote_view:
            return Rejection(
                "remote_view_off",
                t("browser.viewRefused"),
            )
        return None


def daemon_pid(root: Path) -> int | None:
    try:
        pid = int((root / "serve.pid").read_text().strip())
        os.kill(pid, 0)
    except (OSError, ValueError):
        return None
    return pid


class DaemonLauncher:
    def __init__(self, env: BrowserEnv) -> None:
        self._env = env
        self._lock = asyncio.Lock()

    @property
    def running(self) -> bool:
        return daemon_pid(self._env.root) is not None

    async def ensure(self) -> bool:
        async with self._lock:
            if await asyncio.to_thread(self._ready):
                return False
            root = self._env.root
            root.mkdir(mode=0o700, parents=True, exist_ok=True)
            with (root / "daemon.log").open("ab") as log:
                await asyncio.create_subprocess_exec(
                    sys.executable,
                    "-m",
                    "atlas_browserd",
                    "serve",
                    env=self._env.process_env(),
                    stdin=asyncio.subprocess.DEVNULL,
                    stdout=log,
                    stderr=log,
                    cwd=str(root),
                    start_new_session=True,
                )
            deadline = time.monotonic() + READY_TIMEOUT_S
            while not await asyncio.to_thread(self._ready):
                if time.monotonic() > deadline:
                    raise BrowserFailed(
                        500,
                        "browser_failed",
                        t(
                            "browser.slow",
                            seconds=int(READY_TIMEOUT_S),
                            path=root / "daemon.log",
                        ),
                    )
                await asyncio.sleep(0.5)
            return True

    async def stop(self) -> bool:
        pid = daemon_pid(self._env.root)
        if pid is None:
            return False
        with contextlib.suppress(ProcessLookupError):
            os.kill(pid, signal.SIGTERM)
        deadline = time.monotonic() + 15
        while daemon_pid(self._env.root) == pid and time.monotonic() < deadline:
            await asyncio.sleep(0.2)
        with contextlib.suppress(ProcessLookupError):
            if daemon_pid(self._env.root) == pid:
                os.kill(pid, signal.SIGKILL)
        return True

    def _ready(self) -> bool:
        try:
            marker = json.loads((self._env.root / "ready.json").read_text())
        except (OSError, ValueError):
            return False
        port = self._env.policy.browser.cdp_port
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        try:
            with opener.open(f"http://127.0.0.1:{port}/json/version", timeout=1) as resp:
                version = json.loads(resp.read())
        except (OSError, ValueError):
            return False
        return bool(version.get("webSocketDebuggerUrl") == marker.get("cdp"))


class DaemonCommand:
    def __init__(self, env: BrowserEnv) -> None:
        self._env = env

    async def run(self, *args: str, timeout: float = 60.0) -> dict[str, Any]:
        proc = await asyncio.create_subprocess_exec(
            sys.executable,
            "-m",
            "atlas_browserd",
            *args,
            env=self._env.process_env(),
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            out, err = await asyncio.wait_for(proc.communicate(), timeout)
        except TimeoutError:
            with contextlib.suppress(ProcessLookupError):
                proc.kill()
            raise BrowserFailed(
                500, "browser_failed", t("browser.commandSlow", command=args[0])
            ) from None
        lines = [line for line in out.decode(errors="replace").splitlines() if line.strip()]
        try:
            result = json.loads(lines[-1]) if lines else {}
        except ValueError:
            result = {}
        if proc.returncode != 0 or "error" in result:
            detail = result.get("error") or err.decode(errors="replace").strip()[-300:]
            message = t("browser.commandFailed", command=args[0], reason=detail)
            raise BrowserFailed(500, "browser_failed", message)
        return result

    async def slot_of(self, screen: str) -> int | None:
        slot = (await self.run("screen", "slot", screen)).get("slot")
        return int(slot) if isinstance(slot, int) else None


@dataclass
class IdleReaper:
    launcher: DaemonLauncher
    idle_s: float
    clock: Any = time.monotonic
    last_used: float = field(default=0.0)
    views: int = 0
    takeovers: set[str] = field(default_factory=set)

    def __post_init__(self) -> None:
        self.last_used = self.clock()

    def touch(self) -> None:
        self.last_used = self.clock()

    def idle(self) -> bool:
        return (
            self.views == 0 and not self.takeovers and self.clock() - self.last_used > self.idle_s
        )

    async def tick(self) -> bool:
        if not self.launcher.running or not self.idle():
            return False
        return await self.launcher.stop()


@dataclass(frozen=True)
class ViewRequest:
    thread: str
    screen: str

    @classmethod
    def of(cls, head: dict[str, Any]) -> ViewRequest:
        return cls(str(head.get("thread") or ""), str(head.get("screen") or ""))


class ViewSplicer:
    def __init__(
        self, daemon: DaemonCommand, root: Path, reaper: IdleReaper, audit: AuditLog
    ) -> None:
        self._daemon = daemon
        self._root = root
        self._reaper = reaper
        self._audit = audit

    async def splice(self, channel: Channel, request: ViewRequest) -> None:
        try:
            slot = await self._daemon.slot_of(request.screen) if request.screen else None
        except BrowserFailed:
            slot = None
        if slot is None:
            await channel.close(VIEW_NO_SCREEN, localize(t("view.neverUsed")))
            return
        try:
            reader, writer = await asyncio.open_unix_connection(
                str(self._root / f"vnc-{slot}.sock")
            )
        except OSError:
            await channel.close(VIEW_LOST, localize(t("view.unreachable")))
            return
        self._reaper.views += 1
        self._audit.record(t("log.viewed"), t("log.screen", thread=request.thread, slot=slot))

        async def up() -> None:
            async for message in channel:
                writer.write(message if isinstance(message, bytes) else message.encode())
                await writer.drain()

        async def down() -> None:
            while chunk := await reader.read(64 * 1024):
                await channel.send(chunk)

        tasks = [asyncio.create_task(up()), asyncio.create_task(down())]
        try:
            done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            writer.close()
            self._reaper.views -= 1
            self._reaper.touch()
        if tasks[1] in done and not channel.closed:
            await channel.close(VIEW_LOST, localize(t("view.lost")))


class BrowserDesk:
    def __init__(self, policy: LocalPolicy, paths: Paths, audit: AuditLog) -> None:
        self.env = BrowserEnv(paths, policy)
        self.probe = ComponentProbe(self.env)
        self._policy = BrowserPolicy(policy, self.probe)
        self.launcher = DaemonLauncher(self.env)
        self._daemon = DaemonCommand(self.env)
        self.reaper = IdleReaper(self.launcher, policy.browser.idle_stop_s)
        self._audit = audit

    def report(self) -> dict[str, Any]:
        return self.probe.report()

    def cli_env(self, launch: SessionOpen) -> dict[str, str]:
        spec = launch.browser
        if spec is None or self.probe.missing():
            return {}
        session = str(spec.get("session") or launch.thread)
        return self.env.cli_env(session, str(spec.get("screen") or session))

    async def ensure_for_command(self) -> dict[str, Any]:
        try:
            await self._ensure("ensure")
        except BrowserFailed as exc:
            return {"error": localize(exc.message)}
        self.reaper.touch()
        return {"ready": True}

    async def _ensure(self, op: str) -> None:
        if (rejection := self._policy.check(op)) is not None:
            raise BrowserFailed.of(rejection)
        if await self.launcher.ensure():
            self._audit.record(t("log.browserStarted"), str(self.env.root))

    async def on_browser(self, channel: Channel) -> None:
        head = channel.head
        op = str(head.get("op") or "")
        try:
            body = await self._answer(op, head)
            await _send(channel, {"status": 200, "body": body})
        except BrowserFailed as exc:
            if exc.status == 403:
                why = t("log.why", what=op, reason=exc.message)
                self._audit.record(t("log.browserDenied"), why)
            error = {"kind": exc.kind, **told(exc.message)}
            await _send(channel, {"status": exc.status, "body": {"error": error}})
        except ChannelClosed:
            return
        except Exception as exc:
            logger.warning(localize(t("browser.requestFailed", op=op)), exc_info=True)
            error = {"kind": "browser_failed", **told(t("browser.broken", reason=exc))}
            with contextlib.suppress(ChannelClosed):
                await _send(channel, {"status": 500, "body": {"error": error}})
        finally:
            await channel.close()

    async def _answer(self, op: str, head: dict[str, Any]) -> dict[str, Any]:
        screen = str(head.get("screen") or "")
        if op == "status":
            running = self.launcher.running
            slot = await self._daemon.slot_of(screen) if running and screen else None
            return {**self.report(), "running": running, "slot": slot}
        if op == "takeover.open":
            takeover = _takeover_id(head)
            url = str(head.get("url") or "")
            if not url.startswith(("http://", "https://")):
                raise BrowserFailed(400, "invalid_url", t("browser.badUrl"))
            await self._ensure("takeover")
            args = ["takeover", "open", takeover, url, *(["--screen", screen] if screen else [])]
            opened = await self._daemon.run(*args)
            self.reaper.takeovers.add(takeover)
            self.reaper.touch()
            self._audit.record(t("log.takeoverOpened"), f"{head.get('thread')}  {url}")
            return opened
        if op == "takeover.close":
            takeover = _takeover_id(head)
            self.reaper.takeovers.discard(takeover)
            self.reaper.touch()
            if not self.launcher.running:
                return {"closed": False}
            closed = await self._daemon.run("takeover", "close", takeover)
            self._audit.record(t("log.takeoverClosed"), str(head.get("thread") or ""))
            return closed
        if op in ("clipboard.set", "clipboard.get"):
            return await self._clipboard(op, head)
        raise BrowserFailed(400, "unknown_op", t("browser.unknownOp", op=op))

    async def _clipboard(self, op: str, head: dict[str, Any]) -> dict[str, Any]:
        if (rejection := self._policy.check("clipboard")) is not None:
            raise BrowserFailed.of(rejection)
        if not self.launcher.running:
            raise BrowserFailed(409, "browser_not_running", t("browser.notRunning"))
        self.reaper.touch()
        self.env.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        path = self.env.root / f"clip-{uuid.uuid4().hex}.txt"
        try:
            if op == "clipboard.set":
                fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
                with os.fdopen(fd, "w", encoding="utf-8") as f:
                    f.write(str(head.get("text") or ""))
                await self._daemon.run("clipboard", "set", str(path), timeout=15)
                return {}
            await self._daemon.run("clipboard", "get", "--out", str(path), timeout=15)
            return {"text": path.read_text(encoding="utf-8")}
        finally:
            path.unlink(missing_ok=True)

    async def on_view(self, channel: Channel) -> None:
        request = ViewRequest.of(channel.head)
        try:
            if (rejection := self._policy.check("view")) is not None:
                why = localize(rejection.message)
                await channel.close(VIEW_REFUSED, why[:100])
                self._audit.record(t("log.viewDenied"), why)
                return
            if not self.launcher.running:
                await channel.close(VIEW_NO_BROWSER, localize(t("browser.notRunning")))
                return
            splicer = ViewSplicer(self._daemon, self.env.root, self.reaper, self._audit)
            await splicer.splice(channel, request)
        except ChannelClosed:
            return

    async def tick(self) -> None:
        if await self.reaper.tick():
            unused = t("log.unused", seconds=int(self.reaper.idle_s))
            self._audit.record(t("log.browserIdle"), unused)

    async def shutdown(self) -> None:
        if await self.launcher.stop():
            self._audit.record(t("log.browserClosed"), t("log.exiting"))


def _takeover_id(head: dict[str, Any]) -> str:
    raw = str(head.get("takeover") or "")
    if not raw or not all(ch.isalnum() or ch == "-" for ch in raw):
        raise BrowserFailed(400, "invalid_takeover", t("browser.badTakeover"))
    return raw


async def _send(channel: Channel, head: dict[str, Any]) -> None:
    await channel.send(json.dumps(head, ensure_ascii=False))
