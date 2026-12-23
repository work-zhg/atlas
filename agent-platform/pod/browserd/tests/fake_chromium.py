"""假的 Chromium：内存里的浏览器级调试端点，只认 atlas_browserd 用到的命令。

页面不跑脚本：Runtime.evaluate 只认 cdp.py 会发的那几个表达式，别的直接报错。
"""

from __future__ import annotations

import asyncio
import itertools
import json
import re
from collections.abc import AsyncIterator, Mapping
from typing import Any
from urllib.parse import urlsplit

_SET_ITEMS = re.compile(r"\(items => .*?\)\((\[.*\])\)$", re.DOTALL)


class FakeChromium:
    """一个浏览器；connect() 给一条调试连接（可以有几条，看到的是同一份状态）。"""

    def __init__(self) -> None:
        self.cookies: list[dict[str, Any]] = []
        self.storage: dict[str, dict[str, str]] = {}
        self.pages: dict[str, dict[str, Any]] = {}
        #: 被附着过的页面。附着了才能开 Runtime，网站就认得出来
        self.attached: list[str] = []
        self.unreachable: set[str] = set()  # 打不开的源
        self.calls: list[str] = []
        self._ids = itertools.count(1)

    def connect(self) -> Connection:
        return Connection(self)

    def open_page(self, url: str) -> str:
        """浏览器里本来就开着的页面。"""
        target = f"T{next(self._ids)}"
        self.pages[target] = {"targetId": target, "type": "page", "url": url, "title": ""}
        return target

    # ── 命令。参数、返回值照 CDP

    def handle(self, method: str, params: Mapping[str, Any], session: str | None) -> dict[str, Any]:
        self.calls.append(method)
        name = "_" + method.replace(".", "_")
        if session is not None:
            return getattr(self, name)(session.removeprefix("S-"), **params)
        return getattr(self, name)(**params)

    def _Storage_getCookies(self) -> dict[str, Any]:
        return {"cookies": self.cookies}

    def _Storage_setCookies(self, cookies: list[dict[str, Any]]) -> dict[str, Any]:
        def key(c: Mapping[str, Any]) -> tuple[Any, ...]:
            return c["domain"], c["path"], c["name"]

        for new in cookies:
            kept = [c for c in self.cookies if key(c) != key(new)]
            self.cookies = [*kept, {"expires": -1, "session": "expires" not in new, **new}]
        return {}

    def _Storage_clearCookies(self) -> dict[str, Any]:
        self.cookies = []
        return {}

    def _Target_createTarget(self, url: str, **_kw: Any) -> dict[str, Any]:
        return {"targetId": self.open_page(url)}

    def _Target_activateTarget(self, targetId: str) -> dict[str, Any]:
        self._page(targetId)
        return {}

    def _Target_closeTarget(self, targetId: str) -> dict[str, Any]:
        self._page(targetId)
        del self.pages[targetId]
        return {"success": True}

    def _Target_getTargets(self) -> dict[str, Any]:
        infos = [{**p, "attached": t in self.attached} for t, p in self.pages.items()]
        return {"targetInfos": [*infos, {"targetId": "W1", "type": "service_worker", "url": "x"}]}

    def _Target_attachToTarget(self, targetId: str, flatten: bool) -> dict[str, Any]:
        self._page(targetId)
        self.attached.append(targetId)
        return {"sessionId": f"S-{targetId}"}

    # ── 附着的那个页面

    def _Fetch_enable(self, page: str, patterns: list[dict[str, str]]) -> dict[str, Any]:
        self._page(page)["intercepted"] = True
        return {}

    def _Page_navigate(self, page: str, url: str) -> dict[str, Any]:
        # 单元测试里没有网络：没先拦住请求就开页面是错的
        assert self._page(page).get("intercepted"), "没有先 Fetch.enable"
        if urlsplit(url).netloc in {urlsplit(o).netloc for o in self.unreachable}:
            raise CommandError("net::ERR_FAILED")
        self._page(page)["loading"] = url
        return {"frameId": "F1"}

    def _Fetch_fulfillRequest(self, page: str, requestId: str, **_kw: Any) -> dict[str, Any]:
        info = self._page(page)
        info["url"] = info.pop("loading")
        return {}

    def _Runtime_evaluate(self, page: str, expression: str, returnByValue: bool) -> dict[str, Any]:
        parts = urlsplit(self._page(page)["url"])
        origin = f"{parts.scheme}://{parts.netloc}" if parts.netloc else "null"
        if expression == "location.origin":
            return _value(origin)
        store = self.storage.setdefault(origin, {})
        if expression == "Object.entries(localStorage)":
            return _value([list(item) for item in store.items()])
        if expression == "localStorage.clear()":
            store.clear()
            return _value(None)
        written = _SET_ITEMS.match(expression)
        assert written, f"假的 Chromium 不认识这段脚本：{expression}"
        store.update({i["name"]: i["value"] for i in json.loads(written.group(1))})
        return _value(None)

    def _page(self, target: str) -> dict[str, Any]:
        if target not in self.pages:
            raise CommandError("No target with given id found")
        return self.pages[target]


def _value(value: object) -> dict[str, Any]:
    return {"result": {"value": value}}


class CommandError(Exception):
    """命令回了 error。"""


class Connection:
    """WindowOps 用的那一头 WebSocket。"""

    def __init__(self, browser: FakeChromium) -> None:
        self._browser = browser
        self._outbox: asyncio.Queue[str | None] = asyncio.Queue()

    async def send(self, raw: str) -> None:
        msg = json.loads(raw)
        session = msg.get("sessionId")
        reply: dict[str, Any] = {"id": msg["id"]}
        if session is not None:
            reply["sessionId"] = session
        try:
            reply["result"] = self._browser.handle(msg["method"], msg["params"], session)
        except CommandError as exc:
            reply["error"] = {"code": -32000, "message": str(exc)}
        self._outbox.put_nowait(json.dumps(reply))
        if msg["method"] == "Page.navigate" and "result" in reply:
            event = {"method": "Fetch.requestPaused", "sessionId": session}
            self._outbox.put_nowait(json.dumps({**event, "params": {"requestId": "R1"}}))

    async def close(self) -> None:
        self._outbox.put_nowait(None)

    async def __aiter__(self) -> AsyncIterator[str]:
        while (raw := await self._outbox.get()) is not None:
            yield raw
