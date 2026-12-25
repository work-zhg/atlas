from __future__ import annotations

import logging
from typing import Any

from atlas_host import ModeState
from atlas_jsonrpc import ChannelClosed

from ..cli.ports import CliPort
from ..errors import AcpRequestTimeout, AgentRequestFailed

__all__ = ["ModeGuard"]

logger = logging.getLogger(__name__)

_MODE_RANK = {
    "plan": 0,
    "dontAsk": 0,
    "default": 1,
    "acceptEdits": 2,
    "auto": 3,
    "bypassPermissions": 4,
}


def _rank(mode: str) -> int:
    return _MODE_RANK.get(mode, 2)


class ModeGuard:
    def __init__(self, cli: CliPort, *, request_timeout_s: float) -> None:
        self._cli = cli
        self._request_timeout_s = request_timeout_s
        self.desired: str | None = None
        self.current: str | None = None
        self.available: tuple[str, ...] = ()

    def absorb(self, session_id: str) -> None:
        modes = self._cli.client.modes_of(session_id)
        self.current = modes.current if modes else None
        self.available = modes.available if modes else ()

    def observe(self, raw: dict[str, Any]) -> None:
        update = raw.get("update")
        if not isinstance(update, dict):
            return
        kind = update.get("sessionUpdate")
        if kind == "current_mode_update" and isinstance(update.get("currentModeId"), str):
            self.current = update["currentModeId"]
        elif kind == "config_option_update":
            for option in update.get("configOptions") or []:
                if (
                    isinstance(option, dict)
                    and option.get("id") == "mode"
                    and isinstance(option.get("currentValue"), str)
                ):
                    self.current = option["currentValue"]

    async def apply(self, session_id: str, requested: str) -> ModeState:
        self.desired = requested
        if not self.available:
            return ModeState(requested=requested, effective=None, degraded=True)
        before = self.current
        if before != requested:
            if requested not in self.available:
                logger.warning("agent 不支持权限模式 %s（可选：%s）", requested, self.available)
            else:
                try:
                    await self._cli.client.set_mode(
                        session_id, requested, timeout=self._request_timeout_s
                    )
                except (AgentRequestFailed, AcpRequestTimeout, ChannelClosed) as exc:
                    logger.warning("设置权限模式 %s 失败：%s", requested, exc)
                else:
                    if self.current == before:
                        self.current = requested
        return ModeState(
            requested=requested,
            effective=self.current,
            available=list(self.available),
            degraded=self.current != requested,
        )

    async def reapply(self, session_id: str) -> ModeState | None:
        if self.desired is None:
            return None
        return await self.apply(session_id, self.desired)

    @staticmethod
    def too_permissive(mode: ModeState) -> bool:
        if not mode.degraded or mode.requested is None or mode.effective is None:
            return False
        return _rank(mode.effective) > _rank(mode.requested)
