from __future__ import annotations

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

from ..providers.llm.model_platform import ParamType, ParamValue
from ..providers.mcp.review import ReviewStatus


class ModelParamInfo(BaseModel):
    """模型平台上这个模型登记的一个参数：编辑器按它显示要填的项（登记了什么才能填什么）。"""

    key: str
    type: ParamType
    label: str
    description: str = ""
    #: 厂商私有的能力：只有这个模型认，换了模型就不带
    custom: bool = False
    choices: list[ParamValue] | None = None
    #: 枚举每个取值给人看的说法（通用参数才有）
    choice_labels: dict[str, str] | None = None
    minimum: float | None = None
    maximum: float | None = None
    #: 不填时模型平台补的值（没有 = 用厂商自己的默认）
    default: ParamValue | None = None


class ModelInfo(BaseModel):
    model: str
    provider: str
    display_name: str
    context_window: int
    max_output_tokens: int
    #: 模型平台登记的参数（思考、力度、温度……都在这里，没登记的编辑器不显示）
    params: list[ModelParamInfo] = []
    supports_cache: bool
    min_cacheable_tokens: int
    #: 模型平台登记时标了能看图：编辑器据此提示「识图」开关会不会生效（不能看图的模型不装识图工具）
    supports_vision: bool = False
    is_available: bool = Field(
        description="模型平台此刻有能用的线路；false 时调用会报错，选择器置灰不可选"
    )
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
    kind: Literal["builtin", "mcp"]
    display_name: str
    description: str
    available: bool
    #: 前端图标名（内置工具由注册表给；MCP 工具前端按插头显示）
    icon: str = "wrench"
    note: str | None = None
    #: 模型侧实际出现的工具名，不是 name —— bash 的模型侧名是 execute，filesystem 展开成 5 个。
    model_tool_names: list[str] = []
    #: MCP 工具：来源 server（编辑器按它分组）。内置工具为 None
    server: str | None = None
    #: MCP 工具定义的指纹（保存 agent 时记录，运行时比对 —— 技能 / MCP 设计 §9）
    digest: str | None = None
    #: MCP 工具的审查结果。内置工具为 None
    review_status: ReviewStatus | None = None


class ToolStepOut(BaseModel):
    """对话里怎么给人看一次工具调用（engine 的 tool_registry.StepView）。"""

    icon: str
    #: 动作：阅读、运行命令……
    label: str
    #: 从参数里取对象的字段（按顺序取第一个有值的）
    target: list[str] = []


class ToolStepsResponse(BaseModel):
    """平台自己的工具（模型侧名）→ 怎么显示。不在里面的（MCP、CLI 自己的工具）原样显示。"""

    steps: dict[str, ToolStepOut]


class McpSubjectOut(BaseModel):
    """编辑器里 MCP 工具按谁的权限列出：这个智能体的 MCP Key。只在经 MCP 网关时给出。"""

    #: 恒为 agent：MCP 按智能体的 Key 判权，与智能体的权限类型无关
    kind: Literal["user", "agent"] = "agent"
    #: Key 在用户中心的主体。新建、还没保存（还没有 Key）时为空
    uid: UUID | None = None
    #: 智能体的 Key；none = 还没有
    key_status: Literal["active", "blocked", "none"] = "none"
    #: 已启用、但这把 Key 用不了的服务个数（不列出它们，只显示个数）
    hidden_servers: int = 0
    notes: list[str] = []


class ToolListResponse(BaseModel):
    data: list[ToolInfo]
    mcp_subject: McpSubjectOut | None = None


class SpecLimitsOut(BaseModel):
    """保存智能体时服务端会核对的上限：编辑器照它提示，不自己写一份。"""

    #: 所挂技能的描述加起来最多几个字（系统参数 skill.index_budget_chars，运营可以改）
    skill_index_budget_chars: int
    max_knowledge_sets: int
    max_suggested_questions: int
    suggested_question_chars: int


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


class CatalogPreviewSet(BaseModel):
    id: str = Field(max_length=64)
    name: str = Field(max_length=255)
    #: 正在编辑、还没保存的也能预览
    description: str = Field(default="", max_length=2_000)
    #: 里面能读的库的名称
    datasets: list[str] = Field(default_factory=list, max_length=2_000)


class CatalogPreviewIn(BaseModel):
    sets: list[CatalogPreviewSet] = Field(min_length=1, max_length=500)
    #: CLI 智能体看到的工具名和原生的不一样
    kind: Literal["native", "cli"] = "native"


class CatalogPreviewOut(BaseModel):
    """「可查的知识」这一节的原文：和对话时追加进提示词的是同一段代码生成的。"""

    text: str
    #: 每个知识集在里面的那一行，顺序同请求
    lines: list[str]
