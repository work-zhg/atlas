from __future__ import annotations

from typing import Any, Literal
from uuid import UUID

from atlas_engine.contracts.spec import MAX_KNOWLEDGE_SETS
from atlas_engine.runtime.tool_registry import TOOL_REGISTRY
from fastapi import APIRouter

from ...auth.authz import PrincipalDep
from ...deps import AgentServiceDep, EditorOptionsDep, SettingsDep
from ...providers.knowledge import KnowledgeService
from ...schemas.agent import COMPLETION_CHARS, MAX_SUGGESTED_QUESTIONS, SUGGESTED_QUESTION_CHARS
from ...schemas.meta import (
    CatalogPreviewIn,
    CatalogPreviewOut,
    KnowledgeListResponse,
    ModelListResponse,
    SpecLimitsOut,
    ToolListResponse,
    ToolStepOut,
    ToolStepsResponse,
)
from ...services.meta import McpAgent, McpSubject

router = APIRouter(tags=["meta"])


@router.get("/models", response_model=ModelListResponse)
async def list_models(
    service: EditorOptionsDep,
    principal: PrincipalDep,
    agents: AgentServiceDep,
    agent_id: UUID | None = None,
) -> ModelListResponse:
    """可选的模型。agent_id：编辑已有的智能体；新建时不给。

    按这个智能体的客户端 Key 列出（模型管理方案设计 7.2），与权限类型无关。
    """
    if agent_id is None:
        return await service.list_models()
    agent = await agents.get(agent_id, principal=principal)
    return await service.list_models(agent_id=agent.id, agent_name=agent.name)


async def _subject(
    principal: Any, agents: Any, agent_id: UUID | None, auth_subject: str | None
) -> McpSubject:
    if agent_id is not None:
        agent = await agents.get(agent_id, principal=principal)
        acts_as_agent = agent.auth_subject == "agent"
        uid = agent.digital_employee_uid if acts_as_agent else principal.auth_uid
    else:
        acts_as_agent = auth_subject == "agent"
        uid = None if acts_as_agent else principal.auth_uid
    return McpSubject(kind="agent" if acts_as_agent else "user", uid=uid)


@router.get("/tools", response_model=ToolListResponse)
async def list_tools(
    service: EditorOptionsDep,
    principal: PrincipalDep,
    agents: AgentServiceDep,
    agent_id: UUID | None = None,
    auth_subject: Literal["user", "agent"] | None = None,
) -> ToolListResponse:
    """内置工具 + 已接入 MCP 工具。bash 返回 available=false（决策 2）。

    经 MCP 网关时，MCP 工具按这个智能体的 Key 列出（公开服务 + 授给它的），与权限类型无关。
    agent_id：编辑已有的智能体；新建时不给（还没有 Key，只列公开服务）。
    auth_subject：只对知识库有意义，这里不用。
    """
    del auth_subject
    if agent_id is None:
        return await service.list_tools(mcp_agent=McpAgent(None, ""))
    agent = await agents.get(agent_id, principal=principal)
    return await service.list_tools(mcp_agent=McpAgent(agent.id, agent.name))


@router.get("/spec-limits", response_model=SpecLimitsOut)
async def spec_limits(_: PrincipalDep, settings: SettingsDep) -> SpecLimitsOut:
    """编辑器里要提前提示的上限。"""
    return SpecLimitsOut(
        fixed_skills_max=settings.fixed_skills_max,
        fixed_tools_max=settings.fixed_tools_max,
        fixed_tokens_max=settings.fixed_tokens_max,
        max_knowledge_sets=MAX_KNOWLEDGE_SETS,
        max_suggested_questions=MAX_SUGGESTED_QUESTIONS,
        suggested_question_chars=SUGGESTED_QUESTION_CHARS,
        completion_chars=COMPLETION_CHARS,
    )


@router.get("/tools/steps", response_model=ToolStepsResponse)
async def tool_steps(_: PrincipalDep) -> ToolStepsResponse:
    """对话里把平台工具的调用说成人话（阅读 report.md、运行命令 pnpm test）。只有一份，在 engine 的
    工具注册表里；Atlas、TeamFlow、手机端的对话组件都按它显示。"""
    return ToolStepsResponse(
        steps={
            name: ToolStepOut(icon=v.icon, label=v.label, target=list(v.target))
            for name, v in TOOL_REGISTRY.step_views().items()
        }
    )


@router.get("/knowledge-sets", response_model=KnowledgeListResponse)
async def list_knowledge_sets(
    service: EditorOptionsDep,
    principal: PrincipalDep,
    agents: AgentServiceDep,
    agent_id: UUID | None = None,
    auth_subject: Literal["user", "agent"] | None = None,
) -> KnowledgeListResponse:
    """编辑器里可选的知识集，按这个 Agent 的权限主体列出（参数同 /tools）：
    以人为权限 = 当前用户能用的；以 Agent 为权限 = 它的数字员工能用的。
    运行时知识库按同一个主体（X-Auth-Uid）判，用不了的知识集跳过。
    """
    return await service.list_knowledge(await _subject(principal, agents, agent_id, auth_subject))


@router.post("/knowledge-sets/catalog-preview", response_model=CatalogPreviewOut)
async def preview_catalog(
    body: CatalogPreviewIn, _: PrincipalDep, settings: SettingsDep
) -> CatalogPreviewOut:
    """这些知识集在智能体的提示词里是什么样：只渲染，不读知识库。"""
    preview = KnowledgeService(settings).preview(
        [s.model_dump() for s in body.sets], cli=body.kind == "cli"
    )
    return CatalogPreviewOut(text=preview.text, lines=preview.lines)
