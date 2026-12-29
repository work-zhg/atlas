from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable, Collection
from dataclasses import replace
from typing import TYPE_CHECKING, Any
from uuid import UUID

from atlas_engine.contracts.events import EventType
from atlas_engine.contracts.mcp_naming import MCP_PREFIX, tool_id
from atlas_engine.contracts.spec import AgentSpec
from atlas_engine.contracts.tools import ToolSpec

from ...i18n import t
from .cli import cli_mcp_servers
from .gateway import (
    GatewayCatalog,
    GatewayUnavailable,
    forget_access,
    make_mcp_catalog,
    mcp_agent_access,
    platform_catalog,
    servers_in,
)
from .native import CallContext, NativeMcpTools
from .session import KeyAuth, SegmentSessions

if TYPE_CHECKING:
    from atlas_redis import RedisClient

    from ...settings import Settings

__all__ = ["McpToolset", "Notice"]

logger = logging.getLogger(__name__)

Notice = tuple[EventType, dict[str, Any]]


def _unavailable(server: str, message: str, *, agent_id: UUID, whole_server: bool) -> Notice:
    return (
        EventType.MCP_TOOL_SKIPPED,
        {
            "server": server,
            "tools": [tool_id(server, "*")] if whole_server else [],
            "reason": "unavailable",
            "subject": str(agent_id),
            "message": message,
        },
    )


class McpToolset:
    def __init__(self, settings: Settings, redis: RedisClient | None) -> None:
        self._settings = settings
        self._redis = redis

    @staticmethod
    def used_by(spec: AgentSpec) -> bool:
        return any(name.startswith(MCP_PREFIX) for name in spec.tool_names)

    async def attach(
        self, spec: AgentSpec, services: Collection[str], *, agent_id: UUID
    ) -> tuple[AgentSpec, list[Notice]]:
        if not services:
            return spec, []
        try:
            catalog = await platform_catalog(self._settings, self._redis, services)
        except GatewayUnavailable as exc:
            message = t("mcp.notInstalled", exc=exc)
            return spec, [
                _unavailable(name, message, agent_id=agent_id, whole_server=True)
                for name in sorted(services)
            ]
        access = catalog.platform_access()
        picked: list[str] = []
        notices: list[Notice] = []
        for name in sorted(services):
            if tools := access.get(name):
                picked.extend(tool_id(name, t) for t in sorted(tools))
            else:
                message = t("mcp.platformMissing", name=name)
                notices.append(_unavailable(name, message, agent_id=agent_id, whole_server=True))
        names = tuple(dict.fromkeys((*spec.tool_names, *picked)))
        return replace(spec, tool_names=names), notices

    async def _catalog(self, spec: AgentSpec, attached: Collection[str]) -> GatewayCatalog:
        used = servers_in(spec.tool_names)
        if not used & set(attached):
            return await make_mcp_catalog(self._settings, self._redis)
        platform = await platform_catalog(self._settings, self._redis, attached)
        if used <= set(attached):
            return platform
        catalog = await make_mcp_catalog(self._settings, self._redis)
        return catalog.plus(platform.metadata)

    async def tools(
        self,
        spec: AgentSpec,
        ctx: CallContext,
        *,
        agent_id: UUID,
        attached: Collection[str] = (),
    ) -> tuple[list[ToolSpec], list[Notice], Callable[[], Awaitable[None]] | None]:
        if not self.used_by(spec):
            return [], [], None
        s = self._settings
        catalog = await self._catalog(spec, attached)
        try:
            access = await mcp_agent_access(s, agent_id, name=spec.name, owner=ctx.user_id)
        except GatewayUnavailable as exc:
            message = t("mcp.notInstalled", exc=exc)
            return [], self._all_unavailable(spec, agent_id, message), None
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
            access=access.plus(catalog.platform_access()),
            sessions=sessions,
        )
        return tools, notices, sessions.aclose

    async def cli_servers(
        self,
        spec: AgentSpec,
        *,
        agent_id: UUID,
        user_id: UUID,
        grant: str | None,
        attached: Collection[str] = (),
    ) -> tuple[list[dict[str, Any]], list[Notice]]:
        if not self.used_by(spec):
            return [], []
        catalog = await self._catalog(spec, attached)
        try:
            access = await mcp_agent_access(self._settings, agent_id, name=spec.name, owner=user_id)
        except GatewayUnavailable as exc:
            logger.warning("建会话时 MCP 网关不可用，本会话不下发 MCP 服务：%s", exc)
            return [], self._all_unavailable(
                spec, agent_id, t("mcp.notInChat", exc=exc), whole_server=True
            )
        return await cli_mcp_servers(
            spec.tool_names,
            catalog,
            user_id=user_id,
            digests=spec.mcp_tool_digests,
            drift_policy=spec.mcp_drift_policy,
            access=access.plus(catalog.platform_access()),
            grant=grant,
        )

    @staticmethod
    def _all_unavailable(
        spec: AgentSpec, agent_id: UUID, message: str, *, whole_server: bool = False
    ) -> list[Notice]:
        return [
            _unavailable(server, message, agent_id=agent_id, whole_server=whole_server)
            for server in sorted(servers_in(spec.tool_names))
        ]

    def _key_fetcher(
        self, agent_id: UUID, name: str, owner: UUID
    ) -> Callable[[], Awaitable[str | None]]:
        async def fetch() -> str | None:
            forget_access(agent_id)
            try:
                access = await mcp_agent_access(self._settings, agent_id, name=name, owner=owner)
            except GatewayUnavailable:
                return None
            return access.key

        return fetch
