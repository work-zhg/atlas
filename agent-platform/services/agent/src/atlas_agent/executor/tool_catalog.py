from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING
from uuid import UUID

from atlas_engine.contracts.tools import ToolSpec

from ..outbound import current_identity
from ..providers.knowledge import KnowledgeService
from ..providers.mcp import CallContext, McpToolset
from ..providers.mcp.grant import identity_grant
from ..providers.mcp.toolset import Notice
from .segment_data import attached_services

if TYPE_CHECKING:
    from atlas_redis import RedisClient

    from ..settings import Settings
    from .segment_data import Segment

__all__ = ["SegmentTools", "ToolCatalog"]


@dataclass
class SegmentTools:
    mcp: list[ToolSpec] = field(default_factory=list)
    knowledge: list[ToolSpec] = field(default_factory=list)
    notices: list[Notice] = field(default_factory=list)
    closers: list[Callable[[], Awaitable[None]]] = field(default_factory=list)


class ToolCatalog:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    async def for_segment(
        self, segment: Segment, *, run_id: UUID, redis: RedisClient
    ) -> SegmentTools:
        ident = current_identity()
        ctx = CallContext(
            run_id=run_id,
            thread_id=segment.thread_id,
            user_id=segment.thread.created_by_uuid,
            auth_uid=ident.auth_uid if ident else None,
            grant=identity_grant(self._settings, thread=segment.thread_id),
        )
        tools, notices, closer = await McpToolset(self._settings, redis).tools(
            segment.spec,
            ctx,
            agent_id=segment.thread.agent_uuid,
            attached=attached_services(segment, self._settings.skill_platform_services),
            optional=segment.pool.tool_ids if segment.pool is not None else (),
        )
        out = SegmentTools(tools, notices=notices, closers=[closer] if closer else [])
        if segment.knowledge is not None:
            out.knowledge = KnowledgeService(self._settings).tools(
                segment.knowledge,
                segment.spec.knowledge,
                source_ref=f"thread:{segment.thread_id}/run:{run_id}",
            )
        return out
