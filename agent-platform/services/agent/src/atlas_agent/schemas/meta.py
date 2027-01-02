from __future__ import annotations

from typing import Literal
from uuid import UUID

from atlas_servicekit import Said
from pydantic import BaseModel, Field

from ..providers.llm.model_platform import ParamType, ParamValue
from ..providers.mcp.review import ReviewStatus


class ModelParamInfo(BaseModel):
    """模型平台上这个模型登记的一个参数：编辑器按它显示要填的项（登记了什么才能填什么）。"""

    key: str
    type: ParamType
    label: Said
    description: Said = ""
    custom: bool = False
    choices: list[ParamValue] | None = None
    choice_labels: dict[str, Said] | None = None
    minimum: float | None = None
    maximum: float | None = None
    default: ParamValue | None = None


class ModelInfo(BaseModel):
    model: str
    display_name: str
    context_window: int
    max_output_tokens: int
    params: list[ModelParamInfo] = []
    supports_cache: bool
    min_cacheable_tokens: int
    supports_vision: bool = False
    is_available: bool = Field(
        description="模型平台此刻有能用的线路；false 时调用会报错，选择器置灰不可选"
    )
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
    key: ModelKeyOut | None = None


class ToolInfo(BaseModel):
    name: str
    kind: Literal["builtin", "mcp"]
    display_name: Said
    description: Said
    available: bool
    icon: str = "wrench"
    note: Said | None = None
    model_tool_names: list[str] = []
    server: str | None = None
    digest: str | None = None
    review_status: ReviewStatus | None = None
    tokens: int | None = Field(default=None, description="它的说明有多少 token（估算）")


class ToolStepOut(BaseModel):
    """对话里怎么给人看一次工具调用（engine 的 tool_registry.StepView）。"""

    icon: str
    label: Said
    target: list[str] = []


class ToolStepsResponse(BaseModel):
    """平台自己的工具（模型侧名）→ 怎么显示。不在里面的（MCP、CLI 自己的工具）原样显示。"""

    steps: dict[str, ToolStepOut]


class McpSubjectOut(BaseModel):
    """编辑器里 MCP 工具按谁的权限列出：这个智能体的 MCP Key。只在经 MCP 网关时给出。"""

    kind: Literal["user", "agent"] = "agent"
    key_id: UUID | None = None
    key_status: Literal["active", "blocked", "none"] = "none"
    hidden_servers: int = 0
    notes: list[str] = []


class ToolListResponse(BaseModel):
    data: list[ToolInfo]
    mcp_subject: McpSubjectOut | None = None


class SpecLimitsOut(BaseModel):
    """保存智能体时服务端会核对的上限：编辑器照它提示，不自己写一份。"""

    fixed_skills_max: int = Field(description="一个智能体最多选几个技能")
    fixed_tools_max: int = Field(description="最多几个工具：单独选的和技能自带的合在一起算")
    fixed_tokens_max: int = Field(description="这些工具的说明合计最长多少 token")
    max_knowledge_sets: int
    max_suggested_questions: int
    suggested_question_chars: int
    completion_chars: int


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

    kind: Literal["user", "agent"]
    uid: UUID | None = None
    notes: list[str] = []


class KnowledgeListResponse(BaseModel):
    """权限主体能用的知识集（其中至少有一个库能读）—— 运行时知识库按同一个主体判。"""

    data: list[KnowledgeSetInfo]
    subject: KnowledgeSubjectOut


class CatalogPreviewSet(BaseModel):
    id: str = Field(max_length=64)
    name: str = Field(max_length=255)
    description: str = Field(default="", max_length=2_000)
    datasets: list[str] = Field(default_factory=list, max_length=2_000)


class CatalogPreviewIn(BaseModel):
    sets: list[CatalogPreviewSet] = Field(min_length=1, max_length=500)
    kind: Literal["native", "cli"] = "native"


class CatalogPreviewOut(BaseModel):
    """「可查的知识」这一节的原文：和对话时追加进提示词的是同一段代码生成的。"""

    text: str
    lines: list[str]
