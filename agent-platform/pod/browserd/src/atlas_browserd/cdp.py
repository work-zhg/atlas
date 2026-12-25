from __future__ import annotations

import asyncio
import base64
import contextlib
import json
from collections.abc import AsyncIterator, Iterable, Mapping
from contextlib import asynccontextmanager
from typing import Any
from urllib.parse import urlsplit

from .paths import CDP_PORT
from .rawcdp import CdpError, WindowOps, browser_session
from .screens import SLOT_W, SLOTS

__all__ = ["CdpSession", "connect", "origin_of"]

_BLANK = "<!doctype html><html><head><title></title></head><body></body></html>"
_BLANK_BODY = base64.b64encode(_BLANK.encode()).decode()
_OFFSCREEN = {"left": SLOTS * SLOT_W, "top": 0, "width": 800, "height": 600}
_ORIGIN_TIMEOUT_S = 15.0
_STATE_FIELDS = ("name", "value", "domain", "path", "expires", "httpOnly", "secure", "sameSite")
_PARAM_FIELDS = (
    *_STATE_FIELDS,
    "priority",
    "sameParty",
    "sourceScheme",
    "sourcePort",
    "partitionKey",
)


def origin_of(url: str) -> str | None:
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return None
    default = {"http": 80, "https": 443}[parts.scheme]
    port = f":{parts.port}" if parts.port and parts.port != default else ""
    return f"{parts.scheme}://{parts.hostname}{port}"


class CdpSession:
    def __init__(self, windows: WindowOps) -> None:
        self._windows = windows

    async def cookies(self) -> list[dict[str, Any]]:
        return [_cookie_output(c) for c in await self._windows.cookies()]

    async def add_cookies(self, cookies: Iterable[Mapping[str, Any]]) -> int:
        valid = [c for c in map(_cookie_input, cookies) if c is not None]
        if valid:
            params = [_cookie_param(c) for c in valid]
            await self._windows.send("Storage.setCookies", {"cookies": params})
        return len(valid)

    async def clear_cookies(self, domains: Iterable[str]) -> None:
        drop = set(domains)
        current = await self._windows.cookies()
        keep = [c for c in current if c.get("domain") not in drop]
        if len(keep) == len(current):
            return
        await self._windows.send("Storage.clearCookies", {})
        if keep:
            params = [{k: c[k] for k in _PARAM_FIELDS if k in c} for c in keep]
            for param, cookie in zip(params, keep, strict=True):
                if cookie.get("session"):
                    param.pop("expires", None)
            await self._windows.send("Storage.setCookies", {"cookies": params})

    async def page_origins(self) -> set[str]:
        return {o for p in await self._windows.pages() if (o := origin_of(str(p.get("url") or "")))}

    async def local_storage(self, origins: Iterable[str]) -> list[dict[str, Any]]:
        out = []
        # 逐个：本地存储只能站到那个源上读，一个源开一次临时页面
        for origin in sorted(set(origins)):
            try:
                entries = await self._on_blank(origin, "Object.entries(localStorage)")
            except (CdpError, TimeoutError):
                continue
            items = [{"name": str(k), "value": str(v)} for k, v in entries or ()]
            if items:
                out.append({"origin": origin, "localStorage": items})
        return out

    async def set_local_storage(self, origins: Iterable[Mapping[str, Any]]) -> int:
        written = 0
        # 逐个：本地存储只能站到那个源上写，一个源开一次临时页面
        for entry in origins:
            origin = str(entry.get("origin") or "")
            items = [
                {"name": str(i.get("name")), "value": str(i.get("value"))}
                for i in entry.get("localStorage") or ()
                if isinstance(i, Mapping) and i.get("name") is not None
            ]
            if not origin_of(origin) or not items:
                continue
            script = (
                "(items => { for (const i of items) localStorage.setItem(i.name, i.value) })"
                f"({json.dumps(items, ensure_ascii=False)})"
            )
            try:
                await self._on_blank(origin, script)
            except (CdpError, TimeoutError):
                continue
            written += 1
        return written

    async def clear_local_storage(self, origins: Iterable[str]) -> None:
        # 逐个：本地存储只能站到那个源上清，一个源开一次临时页面
        for origin in set(origins):
            with contextlib.suppress(CdpError, TimeoutError):
                await self._on_blank(origin, "localStorage.clear()")

    async def _on_blank(self, origin: str, expression: str) -> Any:
        want = origin_of(origin)
        if want is None:
            raise CdpError(f"不是网页的源：{origin}")
        params = {"url": "about:blank", "newWindow": True, "background": True, **_OFFSCREEN}
        target = str((await self._windows.send("Target.createTarget", params))["targetId"])
        try:
            return await asyncio.wait_for(
                self._evaluate_at(target, want, expression), _ORIGIN_TIMEOUT_S
            )
        finally:
            await self._windows.close(target)

    async def _evaluate_at(self, target: str, origin: str, expression: str) -> Any:
        windows = self._windows
        attached = await windows.send(
            "Target.attachToTarget", {"targetId": target, "flatten": True}
        )
        session = str(attached["sessionId"])
        replies: set[asyncio.Task[Any]] = set()

        def blank(params: dict[str, Any]) -> None:
            reply = {
                "requestId": params["requestId"],
                "responseCode": 200,
                "responseHeaders": [{"name": "Content-Type", "value": "text/html"}],
                "body": _BLANK_BODY,
            }
            task = asyncio.get_running_loop().create_task(
                _quietly(windows.send("Fetch.fulfillRequest", reply, session=session))
            )
            replies.add(task)
            task.add_done_callback(replies.discard)

        windows.on("Fetch.requestPaused", blank, session=session)
        try:
            await windows.send("Fetch.enable", {"patterns": [{"urlPattern": "*"}]}, session=session)
            await windows.send("Page.navigate", {"url": origin + "/"}, session=session)
            while await self._evaluate(session, "location.origin") != origin:
                await asyncio.sleep(0.05)
            return await self._evaluate(session, expression)
        finally:
            windows.off("Fetch.requestPaused", session=session)

    async def _evaluate(self, session: str, expression: str) -> Any:
        result = await self._windows.send(
            "Runtime.evaluate", {"expression": expression, "returnByValue": True}, session=session
        )
        if "exceptionDetails" in result:
            detail = result["exceptionDetails"]
            raise CdpError(str(detail.get("exception", {}).get("description") or detail))
        return result.get("result", {}).get("value")


async def _quietly(work: Any) -> None:
    with contextlib.suppress(CdpError):
        await work


def _cookie_output(cookie: Mapping[str, Any]) -> dict[str, Any]:
    out = {k: cookie[k] for k in _STATE_FIELDS if k in cookie}
    out.setdefault("sameSite", "Lax")
    if cookie.get("session"):
        out["expires"] = -1
    return out


def _cookie_param(cookie: Mapping[str, Any]) -> dict[str, Any]:
    out = dict(cookie)
    if out.get("expires", -1) <= 0:
        out.pop("expires", None)
    return out


def _cookie_input(cookie: Mapping[str, Any]) -> dict[str, Any] | None:
    name, value, domain = cookie.get("name"), cookie.get("value"), cookie.get("domain")
    if not name or value is None or not domain:
        return None
    out: dict[str, Any] = {
        "name": str(name),
        "value": str(value),
        "domain": str(domain),
        "path": str(cookie.get("path") or "/"),
        "httpOnly": bool(cookie.get("httpOnly", False)),
        "secure": bool(cookie.get("secure", False)),
    }
    try:
        expires = float(cookie.get("expires", -1))
    except (TypeError, ValueError):
        expires = -1
    out["expires"] = expires if expires > 0 else -1
    same_site = cookie.get("sameSite")
    if same_site in ("Strict", "Lax", "None"):
        out["sameSite"] = same_site
    return out


@asynccontextmanager
async def connect(port: int = CDP_PORT) -> AsyncIterator[CdpSession]:
    async with browser_session(port) as windows:
        yield CdpSession(windows)
