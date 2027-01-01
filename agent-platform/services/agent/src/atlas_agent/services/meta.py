from __future__ import annotations

import logging
from collections.abc import Container
from dataclasses import dataclass
from typing import Any, Literal
from uuid import UUID

from atlas_base import joined, localize
from atlas_engine.runtime.tool_registry import BASH_TOOL, BUILTIN_TOOLS, MEMORY_TOOL
from atlas_redis import RedisClient
from sqlalchemy.ext.asyncio import AsyncSession

from atlas_agent.i18n import t
from atlas_agent.providers.llm.model_platform import ModelPlatformUnavailable, PlatformModel

from ..errors import CapabilityUnavailable
from ..providers.knowledge import KnowledgeService, KnowledgeUnavailable
from ..providers.mcp import make_mcp_catalog, mcp_agent_access, review_status, tool_id
from ..repositories.model_catalog import ModelCatalogRepository
from ..schemas.meta import (
    KnowledgeBaseBrief,
    KnowledgeListResponse,
    KnowledgeSetInfo,
    KnowledgeSubjectOut,
    McpSubjectOut,
    ModelInfo,
    ModelKeyOut,
    ModelListResponse,
    ModelParamInfo,
    ToolInfo,
    ToolListResponse,
)
from ..services.model_access import ModelManagement
from ..settings import Settings

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class McpSubject:
    kind: Literal["user", "agent"]
    uid: UUID | None


@dataclass(frozen=True)
class McpAgent:
    id: UUID | None
    name: str
    owner: UUID


def _builtin_tools(off: Container[str]) -> list[ToolInfo]:
    return [
        ToolInfo(
            name=tool.name,
            kind="builtin",
            display_name=tool.display_name,
            description=tool.description,
            icon=tool.icon,
            available=tool.implemented and tool.name not in off,
            note=tool.note,
            model_tool_names=list(tool.model_names()),
        )
        for tool in BUILTIN_TOOLS
    ]


class EditorOptions:
    def __init__(
        self,
        session: AsyncSession,
        redis: RedisClient,
        settings: Settings,
    ) -> None:
        self._repo = ModelCatalogRepository(session)
        self._redis = redis
        self._settings = settings

    async def list_models(
        self, *, agent_id: UUID | None = None, agent_name: str = ""
    ) -> ModelListResponse:
        out = ModelKeyOut(status="none")
        try:
            choices = await ModelManagement(self._settings).options(agent_id, agent_name)
        except ModelPlatformUnavailable as exc:
            logger.warning("模型管理平台不可用，模型列表为空：%s", exc)
            out.notes.append(localize(t("model.platformDown", reason=exc)))
            return ModelListResponse(data=[], gateway_reachable=False, key=out)
        key = choices.key
        if key is not None:
            out.status = key.status  # type: ignore[assignment]
        if key is None:
            out.notes.append(localize(t("model.assignAfterSave")))
        elif not choices.assigned and (problem := key.problem()) is not None:
            out.notes.append(localize(t("model.showingAll", problem=problem)))
        rows = {r.model: r for r in await self._repo.list_all()}
        return ModelListResponse(
            data=[_platform_info(m, rows.get(m.name)) for m in choices.models if m.chat],
            gateway_reachable=True,
            key=out,
        )

    async def list_knowledge(self, subject: McpSubject) -> KnowledgeListResponse:
        out = KnowledgeSubjectOut(kind=subject.kind, uid=subject.uid)
        if subject.uid is None:
            out.notes.append(localize(t("knowledge.shareAfterSave")))
            return KnowledgeListResponse(data=[], subject=out)
        try:
            rows = await KnowledgeService(self._settings).readable(subject.uid)
        except KnowledgeUnavailable as exc:
            out.notes.append(localize(t("knowledge.down", exc=exc)))
            return KnowledgeListResponse(data=[], subject=out)
        if rows is None:
            out.notes.append(localize(t("knowledge.notConnected")))
            return KnowledgeListResponse(data=[], subject=out)
        if not rows:
            out.notes.append(
                localize(
                    t("knowledge.noneAgent") if subject.kind == "agent" else t("knowledge.noneYou")
                )
            )
        return KnowledgeListResponse(
            data=[
                KnowledgeSetInfo(
                    id=str(r["id"]),
                    name=str(r.get("name") or ""),
                    description=str(r.get("description") or ""),
                    top_k=int(r.get("top_k") or 4),
                    datasets=[
                        KnowledgeBaseBrief(
                            id=str(d["id"]),
                            name=str(d.get("name") or ""),
                            description=d.get("description"),
                            document_count=int(d.get("document_count") or 0),
                        )
                        for d in r.get("datasets") or []
                    ],
                )
                for r in rows
            ],
            subject=out,
        )

    async def list_tools(self, *, mcp_agent: McpAgent | None = None) -> ToolListResponse:
        off = set()
        if not self._settings.sandbox_enabled:
            off.add(BASH_TOOL)
        if not self._settings.memory_base_url:
            off.add(MEMORY_TOOL)
        tools = _builtin_tools(off)
        if mcp_agent is None or not self._settings.mcp_gateway_url:
            return ToolListResponse(data=tools)
        mcp, subject_out = await self._mcp_tools_for(mcp_agent)
        tools.extend(mcp)
        return ToolListResponse(data=tools, mcp_subject=subject_out)

    async def _mcp_tools_for(self, agent: McpAgent) -> tuple[list[ToolInfo], McpSubjectOut]:
        out = McpSubjectOut(kind="agent")
        try:
            catalog = await make_mcp_catalog(self._settings, self._redis)
            reviews = catalog.reviews()
        except CapabilityUnavailable as exc:
            logger.warning("MCP 网关不可用，工具目录里暂缺 MCP 工具：%s", exc)
            out.notes.append(localize(t("mcp.gatewayDown", reason=exc)))
            return [], out
        enabled = [c.name for c in catalog.servers()]
        if agent.id is None:
            allowed: dict[str, frozenset[str]] = catalog.public_access()
            out.notes.append(localize(t("mcp.publicOnlyNew")))
        else:
            try:
                access = await mcp_agent_access(
                    self._settings, agent.id, name=agent.name, owner=agent.owner
                )
            except CapabilityUnavailable as exc:
                out.notes.append(localize(t("mcp.gatewayDown", reason=exc)))
                return [], out
            out.uid, out.key_status = UUID(access.subject), access.key_status
            allowed = dict(access.servers)
            if access.key is None:
                out.notes.append(localize(t("mcp.keyBlockedEditor")))
        out.hidden_servers = sum(1 for name in enabled if name not in allowed)
        tools: list[ToolInfo] = []
        for name in enabled:
            if name not in allowed:
                continue
            config = catalog.server(name)
            snap = catalog.snapshot(name)
            assert config is not None
            tools.extend(self._tool_infos(name, config, snap, reviews, allowed[name]))
        return tools, out

    @staticmethod
    def _tool_infos(
        name: str, config: Any, snap: Any, reviews: Any, allowed: frozenset[str]
    ) -> list[ToolInfo]:
        out: list[ToolInfo] = []
        for d in snap.tools:
            if d.name not in allowed:
                continue
            status = review_status(config, d, reviews)
            notes = [t("mcp.from", name=name), *d.issues]
            if snap.error:
                notes.append(t("mcp.refreshFailed", error=snap.error))
            out.append(
                ToolInfo(
                    name=tool_id(name, d.name),
                    kind="mcp",
                    display_name=d.name,
                    description=d.description[:500],
                    available=status == "ok",
                    note=joined(notes),
                    model_tool_names=[d.model_name] if d.model_name else [],
                    server=name,
                    digest=d.digest,
                    review_status=status,
                    tokens=d.tokens,
                )
            )
        return out


def _platform_info(m: PlatformModel, row: Any) -> ModelInfo:
    return ModelInfo(
        model=m.name,
        provider="anthropic",
        display_name=m.display_name,
        context_window=m.max_input_tokens or (row.context_window if row else 0),
        max_output_tokens=m.max_output_tokens or (row.max_output_tokens if row else 0),
        params=[
            ModelParamInfo(
                key=p.key,
                type=p.type,
                label=p.label,
                description=p.description,
                custom=p.custom,
                choices=list(p.choices) or None,
                choice_labels=dict(p.choice_labels) or None,
                minimum=p.minimum,
                maximum=p.maximum,
                default=p.default,
            )
            for p in m.params
        ],
        supports_cache=bool(row and row.supports_cache),
        min_cacheable_tokens=row.min_cacheable_tokens if row else 0,
        supports_vision=m.supports_vision,
        is_available=m.reachable,
    )
