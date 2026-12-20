"""元数据服务：编辑器里可选的模型、工具、知识库。

模型：按智能体的客户端 Key 列出（模型管理方案设计 7.2）。平台取不到时**不报错**，
把 gateway_reachable 置 false，让前端能提示（§13.2「不允许静默降级」）。
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Literal
from uuid import UUID

import redis.asyncio as aioredis
from atlas_engine.runtime.tool_registry import BASH_TOOL, BUILTIN_TOOLS, MEMORY_TOOL
from sqlalchemy.ext.asyncio import AsyncSession

from atlas_agent.providers.llm.model_platform import (
    ModelPlatformUnavailable,
    PlatformModel,
    agent_key,
    platform_catalog,
)

from ..config import Settings
from ..errors import CapabilityUnavailable
from ..providers.knowledge import KnowledgeUnavailable, readable_sets_as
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

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class McpSubject:
    """编辑器按谁的权限列知识库（数字员工设计）。

    uid 为空 = 以 Agent 为权限、还没有数字员工。
    """

    kind: Literal["user", "agent"]
    uid: UUID | None


@dataclass(frozen=True)
class McpAgent:
    """编辑器按哪个智能体的 Key 列 MCP 工具（与权限类型无关）。

    id 为空 = 新建、还没保存（还没有 Key，只能选公开服务）。owner：补申请 Key 时的负责人。
    """

    id: UUID | None
    name: str
    owner: UUID


# 内置工具目录从 engine 的注册表派生（tool_registry.py）——
# 此前这里手写一份，与 SUPPORTED_TOOLS / _middleware_for 三处人肉同步，
# 目录「说谎」（标可用但 build_agent 不认）就是那时产生的。
_BUILTIN_TOOLS: tuple[ToolInfo, ...] = tuple(
    ToolInfo(
        name=t.name,
        kind="builtin",
        display_name=t.display_name,
        description=t.description,
        icon=t.icon,
        available=t.implemented,
        note=t.note,
        model_tool_names=list(t.model_names()),
    )
    for t in BUILTIN_TOOLS
)


class MetaService:
    def __init__(
        self,
        session: AsyncSession,
        redis: aioredis.Redis,
        settings: Settings,
    ) -> None:
        self._repo = ModelCatalogRepository(session)
        self._redis = redis
        self._settings = settings

    async def list_models(
        self, *, agent_id: UUID | None = None, agent_name: str = ""
    ) -> ModelListResponse:
        """agent_id：编辑已有的智能体；新建时不给。

        模型管理方案设计 7.2：智能体的客户端 Key 分配了模型就只列它们；还没分配（新建、待分配、
        停用）就先列平台上登记的全部模型，并说明分配之前不能运行。

        ★ 与权限类型无关：同一个智能体对所有使用者能用的模型相同。
        ★ 思考、力度、温度这些参数按模型平台登记的给（ModelInfo.params）；只列对话模型。
        """
        out = ModelKeyOut(status="none")
        try:
            key = await agent_key(self._settings, agent_id, agent_name) if agent_id else None
            if key is not None:
                out.status = key.status  # type: ignore[assignment]
            if key is not None and key.status == "active":
                models = list(key.models)
            else:
                models = await platform_catalog(self._settings)
                if key is None:
                    out.notes.append("保存后由模型管理员给这个智能体分配模型，分配之前它不能运行")
                elif (problem := key.problem()) is not None:
                    out.notes.append(f"{problem}（这里先列出平台上登记的全部模型）")
        except ModelPlatformUnavailable as exc:
            logger.warning("模型管理平台不可用，模型列表为空：%s", exc)
            out.notes.append(f"模型管理平台暂时不可用：{exc}")
            return ModelListResponse(data=[], gateway_reachable=False, key=out)
        rows = {r.model: r for r in await self._repo.list_all()}
        return ModelListResponse(
            data=[_platform_info(m, rows.get(m.name)) for m in models if m.chat],
            gateway_reachable=True,
            key=out,
        )

    async def list_knowledge(self, subject: McpSubject) -> KnowledgeListResponse:
        """编辑器里可选的知识集：权限主体能用的（与运行时、保存时同一道闸门）。

        ★ 以 Agent 为权限、还没有数字员工（第一次保存之前）：一个都不列，提示保存后请库的
          所有者共享给数字员工（同 MCP）。
        """
        out = KnowledgeSubjectOut(kind=subject.kind, uid=subject.uid)
        who = "这个 Agent 的数字员工" if subject.kind == "agent" else "你"
        if subject.uid is None:
            out.notes.append(
                "保存后请库的所有者把知识库共享给这个 Agent 的数字员工，再回来选知识集"
            )
            return KnowledgeListResponse(data=[], subject=out)
        try:
            rows = await readable_sets_as(self._settings, subject.uid)
        except KnowledgeUnavailable as exc:
            out.notes.append(f"知识库服务暂时不可用：{exc}")
            return KnowledgeListResponse(data=[], subject=out)
        if rows is None:
            out.notes.append("服务端未接入知识库服务，不能选知识集")
            return KnowledgeListResponse(data=[], subject=out)
        if not rows:
            out.notes.append(f"{who}还没有能用的知识集：请库的所有者共享给{who}")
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
        # Shell / 记忆是否可用取决于部署是否开启了沙箱、接入了记忆服务 —— 目录不能说谎
        off = set()
        if not self._settings.sandbox_enabled:
            off.add(BASH_TOOL)
        if not self._settings.memory_base_url:
            off.add(MEMORY_TOOL)
        tools = [
            t.model_copy(update={"available": False}) if t.name in off else t
            for t in _BUILTIN_TOOLS
        ]
        if mcp_agent is None or not self._settings.mcp_gateway_url:
            return ToolListResponse(data=tools)
        mcp, subject_out = await self._mcp_tools_for(mcp_agent)
        tools.extend(mcp)
        return ToolListResponse(data=tools, mcp_subject=subject_out)

    async def _mcp_tools_for(self, agent: McpAgent) -> tuple[list[ToolInfo], McpSubjectOut]:
        """只列这个智能体的 Key 能用的服务和工具；别的服务只给个数。

        ★ 和运行时装配同一个闸门：都问网关「这把 Key 能用什么」。
        ★ 新建的智能体还没有 Key：只列公开服务。
        """
        out = McpSubjectOut(kind="agent")
        try:
            catalog = await make_mcp_catalog(self._settings, self._redis)
            reviews = catalog.reviews()
        except CapabilityUnavailable as exc:
            logger.warning("MCP 网关不可用，工具目录里暂缺 MCP 工具：%s", exc)
            out.notes.append(f"MCP 网关暂时不可用：{exc}")
            return [], out
        enabled = [c.name for c in catalog.servers()]
        if agent.id is None:
            allowed: dict[str, frozenset[str]] = catalog.public_access()
            out.notes.append(
                "新建的智能体只能选公开的 MCP 服务：保存后请服务所有者或 MCP 管理员"
                "在 MCP 网关给这个智能体的 Key 分配私有服务"
            )
        else:
            try:
                access = await mcp_agent_access(
                    self._settings, agent.id, name=agent.name, owner=agent.owner
                )
            except CapabilityUnavailable as exc:
                out.notes.append(f"MCP 网关暂时不可用：{exc}")
                return [], out
            out.uid, out.key_status = UUID(access.subject), access.key_status
            allowed = dict(access.servers)
            if access.key is None:
                out.notes.append("这个智能体的 MCP Key 已停用：可以先选，运行时会跳过并提示")
        out.hidden_servers = sum(1 for name in enabled if name not in allowed)
        tools: list[ToolInfo] = []
        for name in enabled:
            if name not in allowed:
                continue
            config = catalog.server(name)
            snap = await catalog.snapshot(name)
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
                continue  # 工具级授权：没授给这把 Key 的不列
            status = review_status(config, d, reviews)
            notes = [f"来自 MCP 服务 {name}", *d.issues]
            if snap.error:
                notes.append(f"最近一次刷新失败：{snap.error}")
            out.append(
                ToolInfo(
                    name=tool_id(name, d.name),
                    kind="mcp",
                    display_name=d.name,
                    description=d.description[:500],
                    available=status == "ok",
                    note="；".join(notes),
                    model_tool_names=[d.model_name] if d.model_name else [],
                    server=name,
                    digest=d.digest,
                    review_status=status,
                )
            )
        return out


def _platform_info(m: PlatformModel, row: Any) -> ModelInfo:
    """平台上的模型 → 编辑器认的形状。规格、参数看平台（登记时填的），缓存看 model_catalog 表。"""
    return ModelInfo(
        model=m.name,
        # 一律走 Anthropic Messages（线路是别的格式由网关转换）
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
