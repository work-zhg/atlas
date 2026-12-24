"""McpToolset：spec 里勾的 MCP 工具 → 这一段能用的东西（c4-model/agent/tools/code-tools-mcp.html）。

服务没注册、工具不存在是配置错误，明确失败；网关不可用就跳过并提示，对话照常（§6.7 ③）。
★ 子智能体的会话记在父智能体名下：用同一把 Key。
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING, Any
from uuid import UUID

from atlas_engine.contracts.events import EventType
from atlas_engine.contracts.mcp_naming import MCP_PREFIX
from atlas_engine.contracts.spec import AgentSpec
from atlas_engine.contracts.tools import ToolSpec

from .cli import cli_mcp_servers
from .gateway import (
    GatewayUnavailable,
    forget_access,
    make_mcp_catalog,
    mcp_agent_access,
    servers_in,
)
from .native import CallContext, NativeMcpTools
from .session import KeyAuth, SegmentSessions

if TYPE_CHECKING:
    from atlas_redis import RedisClient

    from ...settings import Settings

__all__ = ["McpToolset", "Notice"]

logger = logging.getLogger(__name__)

#: 要告诉用户的：(事件类型, 内容)
Notice = tuple[EventType, dict[str, Any]]


class McpToolset:
    def __init__(self, settings: Settings, redis: RedisClient | None) -> None:
        self._settings = settings
        self._redis = redis

    @staticmethod
    def used_by(spec: AgentSpec) -> bool:
        """没用 MCP 的智能体不该因为 MCP 网关不可用而失败：不碰网关。"""
        return any(name.startswith(MCP_PREFIX) for name in spec.tool_names)

    async def tools(
        self, spec: AgentSpec, ctx: CallContext, *, agent_id: UUID
    ) -> tuple[list[ToolSpec], list[Notice], Callable[[], Awaitable[None]] | None]:
        """原生：→ (工具, 要告诉用户的, 段末要关的会话)。漂移 / 没授权 / Key 停用 / 工具停用的不装。

        问网关「这个智能体的 Key 能用哪些服务和工具、Key 是什么」（一次）；工具定义读缓存的
        元数据，装配不连 MCP 服务。同一个 Run 段对同一个服务复用一个会话。
        """
        if not self.used_by(spec):
            return [], [], None
        s = self._settings
        catalog = await make_mcp_catalog(s, self._redis)
        try:
            access = await mcp_agent_access(s, agent_id, name=spec.name, owner=ctx.user_id)
        except GatewayUnavailable as exc:
            return [], self._unavailable(spec, agent_id, f"{exc}，本轮不装这个服务的工具"), None
        sessions = SegmentSessions(
            auth=KeyAuth(access.key) if access.key else None,
            fetch_key=self._key_fetcher(agent_id, spec.name, ctx.user_id),
        )
        notices: list[Notice] = []
        tools = await NativeMcpTools(
            catalog,
            call_timeout_s=s.mcp_call_timeout_s,
            max_result_chars=s.mcp_max_result_chars,
        ).tools_for(
            spec.tool_names,
            ctx,
            digests=spec.mcp_tool_digests,
            drift_policy=spec.mcp_drift_policy,
            reviews=catalog.reviews(),
            notices=notices,
            access=access,
            sessions=sessions,
        )
        return tools, notices, sessions.aclose

    async def cli_servers(
        self, spec: AgentSpec, *, agent_id: UUID, user_id: UUID, grant: str | None
    ) -> tuple[list[dict[str, Any]], list[Notice]]:
        """CLI：→ (下发的服务, 要告诉用户的)。按这个智能体的 Key 过滤、下发它的 Key（与权限类型
        无关）；CLI 自己建会话、拉工具列表。"""
        if not self.used_by(spec):
            return [], []
        catalog = await make_mcp_catalog(self._settings, self._redis)
        try:
            access = await mcp_agent_access(self._settings, agent_id, name=spec.name, owner=user_id)
        except GatewayUnavailable as exc:
            logger.warning("建会话时 MCP 网关不可用，本会话不下发 MCP 服务：%s", exc)
            return [], self._unavailable(
                spec, agent_id, f"{exc}，本会话不下发这个服务", whole_server=True
            )
        return await cli_mcp_servers(
            spec.tool_names,
            catalog,
            user_id=user_id,
            digests=spec.mcp_tool_digests,
            drift_policy=spec.mcp_drift_policy,
            access=access,
            grant=grant,
        )

    @staticmethod
    def _unavailable(
        spec: AgentSpec, agent_id: UUID, message: str, *, whole_server: bool = False
    ) -> list[Notice]:
        return [
            (
                EventType.MCP_TOOL_SKIPPED,
                {
                    "server": server,
                    "tools": [f"mcp:{server}:*"] if whole_server else [],
                    "reason": "unavailable",
                    "subject": str(agent_id),
                    "message": message,
                },
            )
            for server in sorted(servers_in(spec.tool_names))
        ]

    def _key_fetcher(
        self, agent_id: UUID, name: str, owner: UUID
    ) -> Callable[[], Awaitable[str | None]]:
        """Key 被网关拒绝时重新取一次（可能刚被重置）。取不到（网关也不可用）当作没有新 Key。"""

        async def fetch() -> str | None:
            forget_access(agent_id)
            try:
                access = await mcp_agent_access(self._settings, agent_id, name=name, owner=owner)
            except GatewayUnavailable:
                return None
            return access.key

        return fetch
