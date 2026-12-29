from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import platform
import random
import shutil
import socket
import subprocess
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Awaitable, Callable, Mapping
from typing import Any

from atlas_base.context import current_locale
from atlas_base.languages import LOCALE_HEADER
from atlas_base.texts import localize
from atlas_devicelink import BROWSER, FILE, SESSION, VIEW, Channel, Mux
from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import ConnectionClosed

from . import __version__
from .config import LocalPolicy
from .credentials import DeviceCredential
from .i18n import t

__all__ = [
    "Backoff",
    "ChannelRouter",
    "Connector",
    "ControlLink",
    "Fatal",
    "ReportBuilder",
    "gateway_url",
    "pair",
]

logger = logging.getLogger(__name__)

FATAL = {
    4401: t("link.badToken"),
    4426: t("link.tooOld"),
    4409: t("link.elsewhere"),
}


class Fatal(Exception):
    pass


def gateway_url(server: str) -> str:
    return server.rstrip("/") + "/device"


_WS_SCHEME = {"https": "wss", "http": "ws"}


def _ws(url: str) -> str:
    parts = urllib.parse.urlsplit(url)
    return urllib.parse.urlunsplit(
        parts._replace(scheme=_WS_SCHEME.get(parts.scheme, parts.scheme))
    )


class ReportBuilder:
    def __init__(
        self, policy: LocalPolicy, *, browser: Callable[[], dict[str, Any]] | None = None
    ) -> None:
        self._policy = policy
        self._browser = browser

    def build(self) -> dict[str, Any]:
        clis: dict[str, str] = {}
        for name, cli in self._policy.clis.items():
            exe = shutil.which(cli.command[0]) if cli.command else None
            if exe is None:
                continue
            clis[name] = _version_of(cli.command) or ""
        return {
            "os": f"{platform.system()} {platform.release()}",
            "hostname": socket.gethostname(),
            "connector_version": __version__,
            "clis": clis,
            "policy": self._policy.summary(),
            **({"browser": self._browser()} if self._browser is not None else {}),
        }


def _version_of(command: tuple[str, ...]) -> str | None:
    with contextlib.suppress(Exception):
        out = subprocess.run([*command, "--version"], capture_output=True, text=True, timeout=5)
        text = (out.stdout or out.stderr).strip().splitlines()
        if out.returncode == 0 and text:
            return text[0][:40]
    return None


def pair(gateway: str, code: str, report: dict[str, Any]) -> DeviceCredential:
    gw = gateway.rstrip("/")
    body = json.dumps({"code": code.strip().upper(), "report": report}).encode()
    headers = {"Content-Type": "application/json", LOCALE_HEADER: current_locale()}
    req = urllib.request.Request(gw + "/pair", data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            issued = json.loads(resp.read())
    except urllib.error.HTTPError as exc:
        detail = ""
        with contextlib.suppress(Exception):
            detail = json.loads(exc.read())["message"]
        raise Fatal(detail or t("pair.failed", code=exc.code)) from exc
    except OSError as exc:
        raise ConnectionError(t("pair.unreachable", address=gw, reason=exc)) from exc
    return DeviceCredential(
        gw, str(issued["device_uuid"]), str(issued.get("name") or ""), issued["token"]
    )


GATEWAY_LEAVING = 1012


class Backoff:
    MAX_S = 30.0
    SPREAD_S = 5.0

    def __init__(self) -> None:
        self._delay = 0.5

    def next_delay(self) -> float:
        delay = self._delay * random.uniform(0.8, 1.2)
        self._delay = min(self._delay * 2, self.MAX_S)
        return delay

    def spread(self) -> float:
        return random.uniform(0, self.SPREAD_S)

    def reset(self) -> None:
        self._delay = 0.5


class _Transport:
    def __init__(self, ws: ClientConnection) -> None:
        self._ws = ws

    async def send(self, message: str | bytes) -> None:
        await self._ws.send(message)

    async def receive(self) -> str | bytes | None:
        try:
            return await self._ws.recv()
        except ConnectionClosed:
            return None

    async def close(self, code: int = 1000, reason: str = "") -> None:
        await self._ws.close(code, reason)


OnChannel = Callable[[Channel], Awaitable[None]]


class ChannelRouter:
    def __init__(self, handlers: Mapping[str, OnChannel | None]) -> None:
        self._handlers = {kind: h for kind, h in handlers.items() if h is not None}

    async def route(self, channel: Channel) -> None:
        handler = self._handlers.get(channel.kind)
        if handler is None:
            await channel.close(4400, localize(t("link.unknownChannel", kind=channel.kind)))
            return
        await handler(channel)


class ControlLink:
    def __init__(
        self, cred: DeviceCredential, report: ReportBuilder, router: ChannelRouter
    ) -> None:
        self._cred = cred
        self._report = report
        self._router = router
        self._ws: ClientConnection | None = None

    async def run(self, on_online: Callable[[], None]) -> int | None:
        url = _ws(self._cred.gateway) + "/connect"
        ws = await connect(
            url,
            additional_headers={
                "Authorization": f"Bearer {self._cred.token}",
                "X-Connector-Version": __version__,
            },
            max_size=64 * 1024 * 1024,
            ping_interval=20,
            ping_timeout=20,
            open_timeout=15,
        )
        self._ws = ws
        try:
            await ws.send(json.dumps({"t": "hello", "report": self._report.build()}))
            try:
                welcome = json.loads(await ws.recv())
            except ConnectionClosed as exc:
                self._raise_if_fatal(
                    exc.rcvd.code if exc.rcvd else None, exc.rcvd.reason if exc.rcvd else ""
                )
                raise
            name, device = welcome.get("name"), welcome.get("device")
            logger.info(localize(t("link.connected", name=name, device=device)))
            on_online()
            await Mux(_Transport(ws), opener=False, on_open=self._router.route).run()
            self._raise_if_fatal(ws.close_code, ws.close_reason or "")
            return ws.close_code
        finally:
            self._ws = None
            with contextlib.suppress(Exception):
                await ws.close()

    async def close(self) -> None:
        if self._ws is not None:
            with contextlib.suppress(Exception):
                await self._ws.close(1001, localize(t("log.exiting")))

    @staticmethod
    def _raise_if_fatal(code: int | None, reason: str) -> None:
        if code in FATAL:
            raise Fatal(t("log.why", what=FATAL[code], reason=reason) if reason else FATAL[code])


class Connector:
    def __init__(
        self,
        cred: DeviceCredential,
        report: ReportBuilder,
        *,
        on_session: OnChannel,
        on_file: OnChannel,
        on_browser: OnChannel | None = None,
        on_view: OnChannel | None = None,
    ) -> None:
        router = ChannelRouter(
            {SESSION: on_session, FILE: on_file, BROWSER: on_browser, VIEW: on_view}
        )
        self._link = ControlLink(cred, report, router)
        self._backoff = Backoff()
        self._stopping = False
        self.state = "connecting"
        self.connected_at: float | None = None

    async def run(self) -> None:
        while not self._stopping:
            self.state = "connecting"
            code = None
            try:
                code = await self._link.run(self._online)
            except Fatal:
                self.state = "stopped"
                raise
            except Exception as exc:
                logger.warning(localize(t("link.dropped", reason=exc)))
            if self._stopping:
                break
            self.state = "backoff"
            leaving = code == GATEWAY_LEAVING
            await asyncio.sleep(self._backoff.spread() if leaving else self._backoff.next_delay())
        self.state = "stopped"

    def _online(self) -> None:
        self.state = "online"
        self.connected_at = asyncio.get_running_loop().time()
        self._backoff.reset()

    async def stop(self) -> None:
        self._stopping = True
        await self._link.close()
