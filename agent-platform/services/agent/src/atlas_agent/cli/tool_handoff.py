"""CliToolHandoff：开会话时要下发给 CLI 的 MCP 服务（c4-model/agent/tools/code-tools.html）。

网关上的服务（带智能体的 Key 和身份凭据）；绑定了知识集时包括网关上的知识库平台服务。
原生那边是 executor/tool_catalog.py。
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from atlas_tenancy import TenantScope

from ..errors import CapabilityUnavailable
from ..outbound import current_identity
from ..providers.knowledge import KnowledgeService, cli_tool_names
from ..providers.mcp import GatewayUnavailable, McpToolset, mcp_agent_access
from ..providers.mcp.grant import sign_identity_grant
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
        """→ (MCP 连接配置, 要告诉用户的, 知识集目录)。"""
        spec = segment.spec
        grant = self._identity_grant(segment)
        user_id = segment.thread.created_by_uuid
        servers, notices = await McpToolset(self._settings, redis).cli_servers(
            spec, agent_id=segment.thread.agent_uuid, user_id=user_id, grant=grant
        )
        # 知识集（知识集方案 §3.4）：Pod 里的 CLI 经 MCP 网关上的知识库（平台服务）调
        # knowledge_list / knowledge_search；目录（这一刻展开好的知识集）追加进它的系统提示词
        knowledge = KnowledgeService(self._settings)
        resolution = await knowledge.resolve(spec.knowledge)
        notices.extend(resolution.notices())
        if resolution.turn is None:
            return servers, notices, None
        entry = knowledge.cli_entry(key=await self._key(segment), user_id=user_id, grant=grant)
        list_tool, search_tool = cli_tool_names(self._settings.knowledge_mcp_service)
        catalog = resolution.turn.catalog(list_tool=list_tool, search_tool=search_tool)
        return [*servers, entry], notices, catalog

    def _identity_grant(self, segment: Segment) -> str | None:
        """这次会话的身份凭据：会话、按谁判（这一轮的 auth-uid）、发起人、租户。没配密钥 = 不签。"""
        secret = self._settings.mcp_identity_grant_secret
        ident = current_identity()
        if secret is None or ident is None:
            return None
        return sign_identity_grant(
            secret.get_secret_value(),
            thread=segment.thread_id,
            auth_uid=ident.auth_uid or ident.uid,
            uid=ident.uid,
            tenant=TenantScope.require(),
        )

    async def _key(self, segment: Segment) -> str:
        """知识库要用的智能体 Key。网关不可用、Key 停用 = 这一轮用不了知识库，明确失败。"""
        try:
            access = await mcp_agent_access(
                self._settings,
                segment.thread.agent_uuid,
                name=segment.spec.name,
                owner=segment.thread.created_by_uuid,
            )
        except GatewayUnavailable as exc:
            raise CapabilityUnavailable(f"MCP 网关不可用，CLI 用不了知识库：{exc}") from exc
        if access.key is None:
            raise CapabilityUnavailable("这个智能体的 MCP Key 已停用，CLI 用不了知识库")
        return access.key
