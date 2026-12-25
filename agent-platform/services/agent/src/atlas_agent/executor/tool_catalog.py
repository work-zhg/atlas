"""ToolCatalog：原生运行时这一段的外部工具（c4-model/agent/tools/code-tools.html）。

只把 MCP 工具和知识库工具两个领域的结果拼在一起，不属于任何一个。CLI 那边是 cli/tool_handoff.py。
"""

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

if TYPE_CHECKING:
    from atlas_redis import RedisClient

    from ..settings import Settings
    from .segment_data import Segment

__all__ = ["SegmentTools", "ToolCatalog"]


@dataclass
class SegmentTools:
    mcp: list[ToolSpec] = field(default_factory=list)
    knowledge: list[ToolSpec] = field(default_factory=list)
    #: 要告诉用户的：跳过了哪些工具、哪些定义变了
    notices: list[Notice] = field(default_factory=list)
    #: 段末要关的（MCP 会话）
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
            # 执行器在 run 开始时设好的出站身份（以 Agent 为权限时是数字员工）
            auth_uid=ident.auth_uid if ident else None,
            grant=identity_grant(self._settings, thread=segment.thread_id),
        )
        tools, notices, closer = await McpToolset(self._settings, redis).tools(
            segment.spec,
            ctx,
            agent_id=segment.thread.agent_uuid,
            attached=segment.thread.platform_services or (),
        )
        out = SegmentTools(tools, notices=notices, closers=[closer] if closer else [])
        # 知识集（doc/design/knowledge-set-design.html §3.2 第二层）：knowledge_list /
        # knowledge_search。集合和库由工具持有，参数里只有名称
        if segment.knowledge is not None:
            out.knowledge = KnowledgeService(self._settings).tools(
                segment.knowledge, source_ref=f"thread:{segment.thread_id}/run:{run_id}"
            )
        return out
