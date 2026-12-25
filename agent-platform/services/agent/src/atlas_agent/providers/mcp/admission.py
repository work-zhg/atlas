from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from atlas_engine.contracts.events import EventType
from atlas_engine.contracts.mcp_naming import tool_id

from .catalog import McpCatalog, ServerSnapshot
from .gateway import AgentAccess
from .review import ReviewIndex, review_status

__all__ = ["McpAdmission"]

logger = logging.getLogger(__name__)


@dataclass
class McpAdmission:
    catalog: McpCatalog
    access: AgentAccess
    digests: Mapping[str, str]
    drift_policy: str
    reviews: ReviewIndex | None = None
    who: str = "这个智能体"
    notices: list[tuple[EventType, dict[str, Any]]] = field(default_factory=list)

    def tools(self, snap: ServerSnapshot, names: set[str]) -> set[str]:
        if not self._server(snap.server, names):
            return set()
        return self._gate(snap, self._granted(snap, names))

    def whole_server(self, name: str, tools: Sequence[str]) -> bool:
        if (skipped := self._skip_reason(name)) is not None:
            self.notices.append((EventType.MCP_TOOL_SKIPPED, skipped))
            return False
        snap = self.catalog.snapshot(name)

        blocked = False
        for tool_name in tools:
            tool = snap.tool(tool_name)
            ident = f"mcp:{name}:{tool_name}"
            recorded = self.digests.get(ident)
            if tool is not None and recorded and recorded != tool.digest:
                action = "blocked" if self.drift_policy == "block" else "used"
                blocked = blocked or action == "blocked"
                self.notices.append(
                    (
                        EventType.MCP_TOOL_DRIFT,
                        {
                            "tool": ident,
                            "server": name,
                            "old_digest": recorded,
                            "new_digest": tool.digest,
                            "action": action,
                        },
                    )
                )
        if blocked:
            self.notices.append(
                (
                    EventType.MCP_TOOL_DRIFT,
                    {"tool": f"mcp:{name}:*", "server": name, "action": "blocked"},
                )
            )
        return not blocked

    def _server(
        self,
        server: str,
        names: set[str],
    ) -> bool:
        if self.access.allows(server) and self.access.key is not None:
            return True
        who = self.who
        if self.access.key is None:
            reason, message = "no_key", f"{who}的 MCP Key 已停用"
        else:
            reason, message = "forbidden", f"{who}的 MCP Key 没有被授权使用 MCP 服务 {server}"
        logger.warning("跳过 MCP 服务 %s：%s（主体 %s）", server, reason, self.access.subject)
        self.notices.append(
            (
                EventType.MCP_TOOL_SKIPPED,
                {
                    "server": server,
                    "tools": [tool_id(server, n) for n in sorted(names)],
                    "reason": reason,
                    "subject": self.access.subject,
                    "message": f"{message}，本轮跳过；请联系服务所有者或 MCP 管理员",
                },
            )
        )
        return False

    def _granted(
        self,
        snap: ServerSnapshot,
        names: set[str],
    ) -> set[str]:
        allowed = self.access.tools_of(snap.server)
        keep: set[str] = set()
        denied: list[str] = []
        disabled: list[str] = []
        for name in sorted(names):
            tool = snap.tool(name)
            if tool is None:
                keep.add(name)
            elif not tool.usable:
                disabled.append(name)
            elif name not in allowed:
                denied.append(name)
            else:
                keep.add(name)
        for reason, skipped, message in (
            ("forbidden", denied, "这个智能体的 MCP Key 没有被授权使用这些工具"),
            ("unavailable", disabled, "这些工具不可用（管理员停用了，或定义不合规）"),
        ):
            if not skipped:
                continue
            logger.warning("跳过 MCP 工具 %s：%s", [f"{snap.server}__{n}" for n in skipped], reason)
            self.notices.append(
                (
                    EventType.MCP_TOOL_SKIPPED,
                    {
                        "server": snap.server,
                        "tools": [tool_id(snap.server, n) for n in skipped],
                        "reason": reason,
                        "subject": self.access.subject,
                        "message": f"{message}，本轮跳过；请联系服务所有者或 MCP 管理员",
                    },
                )
            )
        return keep

    def _gate(
        self,
        snap: ServerSnapshot,
        names: set[str],
    ) -> set[str]:
        config = self.catalog.server(snap.server)
        assert config is not None
        keep: set[str] = set()
        for name in sorted(names):
            tool = snap.tool(name)
            if tool is None or not tool.usable:
                keep.add(name)
                continue
            ident = tool_id(snap.server, name)
            recorded = self.digests.get(ident)
            status = review_status(config, tool, self.reviews)
            drifted = bool(recorded) and recorded != tool.digest
            action: str
            if status in ("pending_review", "rejected"):
                action = status
            elif drifted:
                action = "blocked" if self.drift_policy == "block" else "used"
            else:
                keep.add(name)
                continue
            if action == "used":
                keep.add(name)
            logger.warning("MCP 工具 %s：%s（digest %s）", ident, action, tool.digest[:12])
            self.notices.append(
                (
                    EventType.MCP_TOOL_DRIFT,
                    {
                        "tool": ident,
                        "server": snap.server,
                        "old_digest": recorded,
                        "new_digest": tool.digest,
                        "action": action,
                    },
                )
            )
        return keep

    def _skip_reason(self, server: str) -> dict[str, Any] | None:
        if self.access.allows(server) and self.access.key is not None:
            return None
        reason = "no_key" if self.access.key is None else "forbidden"
        message = (
            "这个智能体的 MCP Key 已停用"
            if reason == "no_key"
            else f"这个智能体的 MCP Key 没有被授权使用 MCP 服务 {server}"
        )
        return {
            "server": server,
            "tools": [f"mcp:{server}:*"],
            "reason": reason,
            "subject": self.access.subject,
            "message": f"{message}，本会话不下发；请联系服务所有者或 MCP 管理员",
        }
