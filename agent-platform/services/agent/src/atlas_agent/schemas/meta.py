from __future__ import annotations

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field


class ModelInfo(BaseModel):
    model: str
    provider: str
    display_name: str
    context_window: int
    max_output_tokens: int
    supports_thinking: bool
    # 与 supports_thinking 不同：haiku-4-5 支持思考但不支持 adaptive 模式
    supports_adaptive_thinking: bool
    # false 时编辑器不能显示 effort 选择器（传了就 400）
    supports_effort: bool
    supports_cache: bool
    # ★ 前端据此决定编辑器渲染 temperature 滑块还是 effort 选择器
    supports_temperature: bool
    min_cacheable_tokens: int
    #: 模型平台登记时标了能看图：编辑器据此提示「识图」开关会不会生效（不能看图的模型不装识图工具）
    supports_vision: bool = False
    is_available: bool = Field(description="网关巡检结果；false 时编辑器标灰不可选")
    #: 能在编辑器里新选
    selectable: bool = True


class ModelKeyOut(BaseModel):
    """编辑器里的模型从哪来（模型管理方案设计 7.2）。只在经模型管理平台时给出。

    status  none            新建的智能体（还没保存）：列出平台上登记的全部模型
            pending_models  客户端 Key 还没分配模型：同上，保存后要等管理员分配才能运行
            active          列出 Key 的可用模型
            blocked         Key 被停用；no_models 分配的模型都不可用了
    """

    status: Literal["none", "pending_models", "active", "blocked", "no_models"]
    notes: list[str] = []


class ModelListResponse(BaseModel):
    data: list[ModelInfo]
    gateway_reachable: bool = Field(description="false 表示取不到模型列表（模型管理平台不可用）")
    #: 这个智能体的客户端 Key 的状态
    key: ModelKeyOut | None = None


class ToolInfo(BaseModel):
    name: str
    kind: str  # builtin | mcp
    display_name: str
    description: str
    available: bool
    note: str | None = None
    #: 模型侧实际出现的工具名，不是 name —— bash 的模型侧名是 execute，filesystem 展开成 5 个。
    model_tool_names: list[str] = []
    #: MCP 工具：来源 server（编辑器按它分组）。内置工具为 None
    server: str | None = None
    #: MCP 工具定义的指纹（保存 agent 时记录，运行时比对 —— 技能 / MCP 设计 §9）
    digest: str | None = None
    #: MCP：ok | invalid | pending_review | rejected。内置工具为 None
    review_status: str | None = None


class McpSubjectOut(BaseModel):
    """编辑器里 MCP 工具按谁的权限列出：这个智能体的 MCP Key。只在经 MCP 网关时给出。"""

    #: 恒为 agent：MCP 按智能体的 Key 判权，与智能体的权限类型无关
    kind: Literal["user", "agent"] = "agent"
    #: Key 在用户中心的主体。新建、还没保存（还没有 Key）时为空
    uid: UUID | None = None
    #: 智能体的 Key：active | blocked | none（还没有）
    key_status: str = "none"
    #: 已启用、但这把 Key 用不了的服务个数（不列出它们，只显示个数）
    hidden_servers: int = 0
    notes: list[str] = []


class ToolListResponse(BaseModel):
    data: list[ToolInfo]
    mcp_subject: McpSubjectOut | None = None


class KnowledgeBaseBrief(BaseModel):
    id: str
    name: str
    description: str | None = None
    document_count: int = 0


class KnowledgeSetInfo(BaseModel):
    """一个可选的知识集：名称、介绍由维护人在知识库里写；datasets 只列权限主体能读的库。"""

    id: str
    name: str
    description: str = ""
    top_k: int = 4
    datasets: list[KnowledgeBaseBrief] = []


class KnowledgeSubjectOut(BaseModel):
    """编辑器里可选的知识集按谁的权限列出（同 MCP 方案设计 §9.2）。"""

    #: user = 以人为权限（当前用户）；agent = 以 Agent 为权限（它的数字员工）
    kind: Literal["user", "agent"]
    #: 权限主体（用户中心 uid）。以 Agent 为权限、还没有数字员工时为空
    uid: UUID | None = None
    notes: list[str] = []


class KnowledgeListResponse(BaseModel):
    """权限主体能用的知识集（其中至少有一个库能读）—— 运行时知识库按同一个主体判。"""

    data: list[KnowledgeSetInfo]
    subject: KnowledgeSubjectOut
