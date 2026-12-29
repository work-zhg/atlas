from __future__ import annotations

from typing import TYPE_CHECKING, Any

from ..errors import CapabilityUnavailable
from ..executor.segment_data import attached_services
from ..i18n import t
from ..providers.knowledge import KnowledgeService, cli_tool_names
from ..providers.mcp import GatewayUnavailable, McpToolset, mcp_agent_access
from ..providers.mcp.grant import identity_grant
from ..providers.mcp.toolset import Notice

if TYPE_CHECKING:
    from atlas_redis import RedisClient

    from ..executor.segment_data import Segment
    from ..settings import Settings

__all__ = ["CliToolHandoff"]


class CliToolHandoff:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    async def mcp_servers(
        self, segment: Segment, redis: RedisClient
    ) -> tuple[list[dict[str, Any]], list[Notice], str | None]:
        spec = segment.spec
        grant = identity_grant(self._settings, thread=segment.thread_id)
        user_id = segment.thread.created_by_uuid
        agent_id = segment.thread.agent_uuid
        attached = attached_services(segment, self._settings.skill_platform_services)
        toolset = McpToolset(self._settings, redis)
        spec, skipped = await toolset.attach(spec, attached, agent_id=agent_id)
        servers, notices = await toolset.cli_servers(
            spec,
            agent_id=agent_id,
            user_id=user_id,
            grant=grant,
            attached=attached,
        )
        notices = [*skipped, *notices]
        knowledge = KnowledgeService(self._settings)
        resolution = await knowledge.resolve(spec.knowledge)
        notices.extend(resolution.notices())
        if resolution.turn is None:
            return servers, notices, None
        entry = knowledge.cli_entry(key=await self._key(segment), user_id=user_id, grant=grant)
        list_tool, search_tool = cli_tool_names(self._settings.knowledge_mcp_service)
        catalog = resolution.turn.catalog(list_tool=list_tool, search_tool=search_tool)
        return [*servers, entry], notices, catalog

    async def _key(self, segment: Segment) -> str:
        try:
            access = await mcp_agent_access(
                self._settings,
                segment.thread.agent_uuid,
                name=segment.spec.name,
                owner=segment.thread.created_by_uuid,
            )
        except GatewayUnavailable as exc:
            raise CapabilityUnavailable(t("cli.gatewayDown", exc=exc)) from exc
        if access.key is None:
            raise CapabilityUnavailable(t("cli.keyBlocked"))
        return access.key
