from __future__ import annotations

import asyncio
import contextlib
import itertools
import json
from collections.abc import AsyncIterator, Callable, Mapping
from contextlib import asynccontextmanager
from typing import Any

from .paths import CDP_PORT

__all__ = ["CdpError", "WindowOps", "browser_session"]


class CdpError(RuntimeError):
    pass


class WindowOps:
    def __init__(self, ws: Any) -> None:
        self._ws = ws
        self._ids = itertools.count(1)
        self._pending: dict[int, asyncio.Future[dict[str, Any]]] = {}
        self._handlers: dict[tuple[str, str | None], list[Callable[[dict[str, Any]], None]]] = {}
        self._closed = asyncio.Event()
        self._reader = asyncio.get_running_loop().create_task(self._read())

    async def new_window(self, url: str, bounds: Mapping[str, int] | None = None) -> str:
        params: dict[str, Any] = {"url": url, "newWindow": True, **(bounds or {})}
        target = str((await self.send("Target.createTarget", params))["targetId"])
        await self.activate(target)
        return target

    async def window_of(self, target: str) -> tuple[int, dict[str, Any]]:
        found = await self.send("Browser.getWindowForTarget", {"targetId": target})
        return int(found["windowId"]), dict(found["bounds"])

    async def move_window(self, window_id: int, bounds: Mapping[str, int]) -> None:
        await self.send(
            "Browser.setWindowBounds", {"windowId": window_id, "bounds": {"windowState": "normal"}}
        )
        await self.send("Browser.setWindowBounds", {"windowId": window_id, "bounds": dict(bounds)})

    async def move_target(self, target: str, bounds: Mapping[str, int]) -> None:
        window, _ = await self.window_of(target)
        await self.move_window(window, bounds)

    async def activate(self, target: str) -> bool:
        try:
            await self.send("Target.activateTarget", {"targetId": target})
        except CdpError:
            return False
        return True

    async def close(self, target: str) -> None:
        with contextlib.suppress(CdpError):
            await self.send("Target.closeTarget", {"targetId": target})

    async def pages(self) -> list[dict[str, Any]]:
        infos = (await self.send("Target.getTargets", {})).get("targetInfos") or ()
        return [dict(i) for i in infos if i.get("type") == "page"]

    async def page(self, target: str) -> dict[str, Any] | None:
        return next((p for p in await self.pages() if p.get("targetId") == target), None)

    async def cookies(self) -> list[dict[str, Any]]:
        return [dict(c) for c in (await self.send("Storage.getCookies", {})).get("cookies") or ()]

    async def on_target_created(self, handler: Callable[[dict[str, Any]], None]) -> None:
        self.on("Target.targetCreated", lambda params: handler(params["targetInfo"]))
        await self.send("Target.setDiscoverTargets", {"discover": True})

    def on(
        self,
        method: str,
        handler: Callable[[dict[str, Any]], None],
        *,
        session: str | None = None,
    ) -> None:
        self._handlers.setdefault((method, session), []).append(handler)

    def off(self, method: str, *, session: str | None = None) -> None:
        self._handlers.pop((method, session), None)

    async def disconnected(self) -> None:
        await self._closed.wait()

    async def send(
        self,
        method: str,
        params: Mapping[str, Any] | None = None,
        *,
        session: str | None = None,
    ) -> dict[str, Any]:
        if self._closed.is_set():
            raise CdpError("和 Chromium 的调试连接断了")
        msg_id = next(self._ids)
        future: asyncio.Future[dict[str, Any]] = asyncio.get_running_loop().create_future()
        self._pending[msg_id] = future
        try:
            message: dict[str, Any] = {"id": msg_id, "method": method, "params": params or {}}
            if session is not None:
                message["sessionId"] = session
            await self._ws.send(json.dumps(message))
        except Exception as exc:
            self._pending.pop(msg_id, None)
            raise CdpError(f"{method} 发不出去：{exc}") from exc
        return await future

    async def aclose(self) -> None:
        self._reader.cancel()
        with contextlib.suppress(asyncio.CancelledError, Exception):
            await self._reader
        with contextlib.suppress(Exception):
            await self._ws.close()

    async def _read(self) -> None:
        try:
            async for raw in self._ws:
                msg = json.loads(raw)
                if "id" in msg:
                    future = self._pending.pop(int(msg["id"]), None)
                    if future is None or future.done():
                        continue
                    if "error" in msg:
                        error = msg["error"]
                        future.set_exception(CdpError(str(error.get("message") or error)))
                    else:
                        future.set_result(dict(msg.get("result") or {}))
                    continue
                key = (str(msg.get("method")), msg.get("sessionId"))
                for handler in list(self._handlers.get(key, ())):
                    handler(dict(msg.get("params") or {}))
        except Exception:
            pass
        finally:
            self._closed.set()
            for future in self._pending.values():
                if not future.done():
                    future.set_exception(CdpError("和 Chromium 的调试连接断了"))
            self._pending.clear()


@asynccontextmanager
async def browser_session(port: int = CDP_PORT) -> AsyncIterator[WindowOps]:
    from websockets.asyncio.client import connect

    from .supervisor import cdp_version

    version = await asyncio.to_thread(cdp_version, port, 3.0)
    if not version or not version.get("webSocketDebuggerUrl"):
        raise CdpError("连不上 Chromium 的调试端口：浏览器没在运行")
    ws = await connect(
        str(version["webSocketDebuggerUrl"]), max_size=None, proxy=None, open_timeout=10
    )
    ops = WindowOps(ws)
    try:
        yield ops
    finally:
        await ops.aclose()
