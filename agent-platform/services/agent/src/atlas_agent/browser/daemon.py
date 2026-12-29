from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
import logging
import shlex
import time
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any
from uuid import UUID, uuid4

from pydantic import SecretStr

from ..i18n import t
from ..sandbox.base.execution.ports import SandboxExec
from ..sandbox.base.execution.values import CommandGone, CommandSpec
from ..sandbox.provisioning.model import SandboxRef
from .login import BrowserNotConfigured, Site, StateBundle

__all__ = ["DAEMON", "STATE_DIR", "Captured", "DaemonClient", "DaemonError", "ViewKey"]

logger = logging.getLogger(__name__)

DAEMON = "atlas-browserd"
STATE_DIR = "/tmp/atlas-browser"
VIEW_KEY_ENV = "ATLAS_BROWSER_VIEW_KEY"
VIEW_USER = "atlas"


class DaemonError(RuntimeError):
    pass


@dataclass(frozen=True)
class Captured:
    domains: tuple[str, ...]
    state: StateBundle

    def sites(self) -> set[Site]:
        out: set[Site] = set()
        for domain in self.domains:
            try:
                out.add(Site.of(domain))
            except ValueError:
                continue
        return out


class ViewKey:
    def __init__(self, secret: SecretStr) -> None:
        self._secret = secret.get_secret_value().encode()

    def secret_for(self, sandbox_uuid: UUID) -> str:
        if not self._secret:
            raise BrowserNotConfigured(t("browser.noViewSecret"))
        digest = hmac.new(self._secret, str(sandbox_uuid).encode(), hashlib.sha256).digest()
        return base64.urlsafe_b64encode(digest).decode().rstrip("=")

    def auth_header(self, sandbox_uuid: UUID) -> dict[str, str]:
        token = base64.b64encode(f"{VIEW_USER}:{self.secret_for(sandbox_uuid)}".encode()).decode()
        return {"Authorization": f"Basic {token}"}


class DaemonClient:
    CALL_TIMEOUT_S = 60
    READY_TIMEOUT_S = 90

    def __init__(self, exec: SandboxExec, *, poll_s: float = 0.2) -> None:
        self._exec = exec
        self._poll_s = poll_s

    async def start(
        self,
        ref: SandboxRef,
        view_key: str,
        bundle: StateBundle,
        *,
        env: Mapping[str, str] | None = None,
    ) -> None:
        sid = ref.sandbox_uuid
        log = f"{STATE_DIR}/daemon.log"
        command = f"mkdir -p {STATE_DIR} && exec {DAEMON} serve >> {log} 2>&1"
        await self._exec.spawn(
            sid, CommandSpec(command, cwd="/tmp", env={**(env or {}), VIEW_KEY_ENV: view_key})
        )
        await self.call(
            ref,
            ["status", "--wait", str(self.READY_TIMEOUT_S)],
            timeout_s=self.READY_TIMEOUT_S + 10,
        )
        if not bundle.empty():
            path = f"{STATE_DIR}/import-{uuid4().hex}.json"
            await self._upload(ref, path, bundle.dumps())
            await self.call(ref, ["state", "import", path])

    async def export(
        self, ref: SandboxRef, sites: Iterable[Site], *, origins: Iterable[str] = ()
    ) -> StateBundle:
        names = sorted(s.name for s in sites)
        if not names:
            return StateBundle()
        path = f"{STATE_DIR}/export-{uuid4().hex}.json"
        args = ["state", "export", "--sites", ",".join(names)]
        if wanted := sorted(set(origins)):
            args += ["--origins", ",".join(wanted)]
        await self.call(ref, [*args, "--out", path])
        return StateBundle.loads(await self._take(ref, path))

    async def forget(self, ref: SandboxRef, site: Site) -> None:
        await self.call(ref, ["state", "forget", site.name])

    async def takeover_open(
        self, ref: SandboxRef, takeover_id: str, url: str, *, screen: str
    ) -> None:
        await self.call(ref, ["takeover", "open", takeover_id, url, "--screen", screen])

    async def screen_token(self, ref: SandboxRef, screen: str) -> str | None:
        result = await self.call(ref, ["screen", "slot", screen])
        token = result.get("token")
        return str(token) if token else None

    async def takeover_close(self, ref: SandboxRef, takeover_id: str) -> Captured:
        path = f"{STATE_DIR}/takeover-{uuid4().hex}.json"
        await self.call(ref, ["takeover", "close", takeover_id, "--out", path])
        data = json.loads(await self._take(ref, path))
        return Captured(
            domains=tuple(str(d) for d in data.get("domains") or ()),
            state=StateBundle.parse(data.get("state")),
        )

    async def clipboard_set(self, ref: SandboxRef, text: str) -> None:
        path = f"{STATE_DIR}/clipboard-{uuid4().hex}.txt"
        await self._upload(ref, path, text.encode())
        await self.call(ref, ["clipboard", "set", path])

    async def clipboard_get(self, ref: SandboxRef) -> str:
        path = f"{STATE_DIR}/clipboard-{uuid4().hex}.txt"
        await self.call(ref, ["clipboard", "get", "--out", path])
        return (await self._take(ref, path)).decode(errors="replace")

    async def call(
        self, ref: SandboxRef, args: list[str], *, timeout_s: float | None = None
    ) -> dict[str, Any]:
        sid = ref.sandbox_uuid
        limit = timeout_s or self.CALL_TIMEOUT_S
        command = shlex.join([DAEMON, *args])
        cmd_id = await self._exec.spawn(
            sid, CommandSpec(command, cwd="/tmp", timeout_s=int(limit) + 5)
        )
        deadline = time.monotonic() + limit
        try:
            while (status := await self._exec.status(sid, cmd_id)).running:
                if time.monotonic() > deadline:
                    await self._exec.interrupt(sid, cmd_id)
                    raise DaemonError(t("browser.daemonTimeout", args=args[0]))
                await asyncio.sleep(self._poll_s)
            output = await self._output(ref, cmd_id)
        except CommandGone as exc:
            raise DaemonError(t("browser.daemonNoResult", args=args[0])) from exc
        result = _last_json(output)
        if status.exit_code != 0:
            reason = result.get("error") or output.decode(errors="replace")[-300:].strip()
            raise DaemonError(t("browser.daemonFailed", args=" ".join(args[:2]), reason=reason))
        return result

    async def _output(self, ref: SandboxRef, cmd_id: str) -> bytes:
        out, cursor = b"", 0
        while True:
            chunk = await self._exec.read(ref.sandbox_uuid, cmd_id, cursor)
            if not chunk.data:
                return out
            out, cursor = out + chunk.data, chunk.cursor

    async def _upload(self, ref: SandboxRef, path: str, data: bytes) -> None:
        files = await self._exec.open_files(ref.sandbox_uuid)
        try:
            await asyncio.to_thread(files.mkdir, STATE_DIR)
            await asyncio.to_thread(files.upload, path, data)
        finally:
            files.close()

    async def _take(self, ref: SandboxRef, path: str) -> bytes:
        files = await self._exec.open_files(ref.sandbox_uuid)
        try:
            data = await asyncio.to_thread(files.download, path)
            try:
                await asyncio.to_thread(files.remove, [path])
            except Exception:
                logger.warning("删沙箱 %s 里的登录态文件 %s 失败", ref.sandbox_uuid, path)
        finally:
            files.close()
        if data is None:
            raise DaemonError(t("browser.daemonNoFile"))
        return data


def _last_json(output: bytes) -> dict[str, Any]:
    for line in reversed(output.decode(errors="replace").splitlines()):
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            value = json.loads(line)
        except ValueError:
            continue
        if isinstance(value, dict):
            return value
    return {}
