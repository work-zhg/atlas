from __future__ import annotations

import asyncio
import json
import logging
import os
from collections.abc import Iterable, Mapping
from typing import Any

from .cdp import CdpSession, origin_of
from .paths import Paths
from .rawcdp import CdpError, WindowOps
from .screens import SLOT_H, SLOT_W, ScreenTable, Slot

__all__ = ["PopupKeeper", "SiteDiff", "TakeoverWindows"]

logger = logging.getLogger("atlas_browserd")


class SiteDiff:
    @staticmethod
    def key(cookie: Mapping[str, Any]) -> tuple[str, str, str]:
        return (
            str(cookie.get("domain", "")).lower().lstrip("."),
            str(cookie.get("name", "")),
            str(cookie.get("value", "")),
        )

    @classmethod
    def changed(
        cls, before: Iterable[Mapping[str, Any]], after: Iterable[Mapping[str, Any]]
    ) -> list[str]:
        seen = {cls.key(c) for c in before}
        return sorted({k[0] for c in after if (k := cls.key(c)) not in seen and k[0]})


class TakeoverWindows:
    def __init__(self, windows: WindowOps, paths: Paths) -> None:
        self._windows = windows
        self._paths = paths

    def _record(self, takeover_id: str) -> Any:
        safe = "".join(ch for ch in takeover_id if ch.isalnum() or ch == "-")
        if not safe:
            raise ValueError("接管号不合法")
        return self._paths.takeovers / f"{safe}.json"

    async def open(self, takeover_id: str, url: str, screen: str | None = None) -> dict[str, Any]:
        slot = ScreenTable(self._paths).acquire(screen) if screen else None
        record = self._record(takeover_id)
        if record.exists():
            target = json.loads(record.read_text()).get("target")
            if target and await self._windows.activate(target):
                return {"target": target, "reused": True}
        before = await self._windows.cookies()
        target = await self._windows.new_window(url, slot.bounds if slot else None)
        record.write_text(json.dumps({"target": target, "before": before}))
        os.chmod(record, 0o600)
        return {"target": target, "reused": False}

    async def close(self, takeover_id: str, state: CdpSession | None = None) -> dict[str, Any]:
        record = self._record(takeover_id)
        data = json.loads(record.read_text()) if record.exists() else {}
        target = data.get("target")
        result: dict[str, Any] = {"closed": bool(target)}
        if state is not None:
            after = await state.cookies()
            before = data.get("before", after)
            origins = await state.page_origins()
            page = await self._windows.page(target) if target else None
            if page and (origin := origin_of(str(page.get("url") or ""))) is not None:
                origins.add(origin)
            result = {
                "domains": SiteDiff.changed(before, after),
                "state": {"cookies": after, "origins": await state.local_storage(origins)},
            }
        if target:
            await self._windows.close(target)
        record.unlink(missing_ok=True)
        return result


class PopupKeeper:
    SETTLE_S = 0.3

    def __init__(self, windows: WindowOps) -> None:
        self._windows = windows
        self._tasks: set[asyncio.Task[None]] = set()

    async def run(self) -> dict[str, Any]:
        await self._windows.on_target_created(self._created)
        await self._windows.disconnected()
        return {"stopped": "Chromium 断开了"}

    def _created(self, info: dict[str, Any]) -> None:
        if info.get("type") != "page" or not info.get("openerId"):
            return
        rehome = self.rehome(info["targetId"], info["openerId"])
        task = asyncio.get_running_loop().create_task(rehome)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def rehome(self, target: str, opener: str) -> None:
        await asyncio.sleep(self.SETTLE_S)
        try:
            window, bounds = await self._windows.window_of(target)
            opener_window, opener_bounds = await self._windows.window_of(opener)
            if window == opener_window:
                return
            slot = Slot.at(int(opener_bounds["left"]))
            if Slot.at(int(bounds["left"])) == slot:
                return
            width = min(int(bounds.get("width") or SLOT_W), SLOT_W)
            height = min(int(bounds.get("height") or SLOT_H), SLOT_H)
            await self._windows.move_window(
                window, {"left": slot.left, "top": 0, "width": width, "height": height}
            )
        except (CdpError, KeyError, ValueError):
            logger.debug("挪弹窗 %s 失败", target, exc_info=True)
