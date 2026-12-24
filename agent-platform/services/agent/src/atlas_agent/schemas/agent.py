"""智能体 API schema（文档 §11.1）。

这里是 server 与 engine 的接缝：请求体 → engine 的 AgentSpec dataclass。
**保存时就调用 spec.validate()**，配置错误在编辑器点保存的瞬间就被拒，而不是等到某次 run
才失败（§3 D3）。模型收不收某个参数不在这里判断：参数按 key-value 原样发，由模型网关按
模型登记的参数整理（编辑器按登记的参数显示表单）。
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Literal, TypedDict
from uuid import UUID

from atlas_engine.contracts import APPROVAL_MODES, ApprovalMode, InvalidSpec
from atlas_engine.contracts.spec import (
    MAX_KNOWLEDGE_SETS,
    AgentKind,
    AgentSpec,
    ApprovalSpec,
    CliModelSource,
    CliPlacement,
    CliSpec,
    CompactionSpec,
    KnowledgeSpec,
    LimitSpec,
    McpDriftPolicy,
    ModelSpec,
    PermissionMode,
    SandboxProfile,
    SandboxSpec,
    SkillRefSpec,
    SubAgentSpec,
)
from atlas_ucclient import GrantLevel, LevelName, UserStatus
from pydantic import (
    AfterValidator,
    BaseModel,
    Field,
    ValidationError,
    field_validator,
    model_validator,
)
from pydantic.json_schema import SkipJsonSchema

from ..providers.llm.model_platform import ParamValue

AgentStatus = Literal["draft", "enabled", "archived"]
#: 权限类型（数字员工设计 §7.1）：user = 以人为权限，agent = 以 Agent 为权限
AuthSubject = Literal["user", "agent"]
SessionMode = Literal["persistent", "ephemeral"]


class AgentArchivedOut(TypedDict):
    archived: Literal[True]
    #: 跟着归档了几个会话
    archived_threads: int


SLUG_PATTERN = r"^[a-z][a-z0-9-]{1,62}[a-z0-9]$"


#: 迁移 0058 之前智能体配置里的三个固定参数字段
_LEGACY_MODEL_FIELDS = ("effort", "thinking", "temperature")


class ModelSpecIn(BaseModel):
    model: str
    provider: Literal["anthropic", "openai"] = "anthropic"
    #: 模型参数（key-value）：通用参数（thinking、effort、temperature……）和模型平台上登记的
    #: 定制参数。只存用户设过的；能传哪些 key、没设的补什么，由模型平台的登记决定
    params: dict[str, ParamValue] = Field(default_factory=dict, max_length=50)
    max_output_tokens: int = Field(default=16_384, gt=0)
    prompt_cache: bool = True

    @model_validator(mode="before")
    @classmethod
    def _legacy_fields(cls, data: Any) -> Any:
        """老格式（迁移 0058 之前）的 effort / thinking / temperature 读成 params，含义不变。

        ★ 快照纪律（tests/test_spec_snapshots.py）：老格式必须永远能读。thinking=auto、
          effort / temperature 为空 = 没设，交给模型平台按登记补。"""
        if not isinstance(data, dict) or not any(k in data for k in _LEGACY_MODEL_FIELDS):
            return data
        out = {k: v for k, v in data.items() if k not in _LEGACY_MODEL_FIELDS}
        params = dict(out.get("params") or {})
        if data.get("thinking") in ("adaptive", "off"):
            params.setdefault("thinking", data["thinking"])
        for key in ("effort", "temperature"):
            if data.get(key) is not None:
                params.setdefault(key, data[key])
        out["params"] = params
        return out

    @field_validator("params", mode="before")
    @classmethod
    def _plain_values(cls, value: Any) -> Any:
        # 空的 = 没设。值只能是标量（数字、文字、真假）：参数写成厂商字段时原样放进请求
        if not isinstance(value, dict):
            return value
        kept = {k: v for k, v in value.items() if v is not None}
        for key, item in kept.items():
            if not isinstance(item, str | int | float | bool) or len(key) > 64:
                raise ValueError(f"参数 {key} 的值只能是数字、文字或真假")
        return kept

    def to_engine(self) -> ModelSpec:
        return ModelSpec(
            model=self.model,
            provider=self.provider,
            params=dict(self.params),
            max_output_tokens=self.max_output_tokens,
            prompt_cache=self.prompt_cache,
        )


class SkillRefIn(BaseModel):
    """agent 引用一个技能。

    ★ version=None 只在**请求体**里合法，表示"用当前版本"。服务层在落库
      前解析成具体版本号 —— 于是存进 agent_version.spec 的永远是确定版本，
      历史 run 可精确复现，技能升级不会悄悄改变已有配置的含义。

    ★ 快照纪律（tests/test_spec_snapshots.py）：必填集合只有 slug，
      version 必须有默认值。
    """

    slug: str = Field(pattern=r"^[a-z][a-z0-9-]{0,62}$")
    version: int | None = None

    def to_engine(self) -> SkillRefSpec:
        # ★ 落库前服务层必须已把 version 钉死（AgentService._pin_skills）。
        #   此前这里写的是 `version or 0`：没钉死的引用悄悄变成 v0，建会话时才因
        #   找不到 _skills/<slug>/0/ 失败 —— 报错离病根很远。
        if self.version is None:
            raise InvalidSpec(f"技能 {self.slug} 没有钉死版本号", skill=self.slug)
        return SkillRefSpec(slug=self.slug, version=self.version)


class CompactionSpecIn(BaseModel):
    enabled: bool = True
    trigger_ratio: float = Field(default=0.8, gt=0, lt=1)
    target_ratio: float = Field(default=0.40, gt=0, lt=1)
    keep_recent_turns: int = Field(default=3, ge=1)
    #: 空 = 用智能体自己的模型
    summarizer_model: str = ""
    clear_ratio: float = Field(default=0.6, gt=0, lt=1)
    warn_ratio: float = Field(default=0.9, gt=0, lt=1)
    keep_recent_tool_results: int = Field(default=5, ge=0, le=100)
    restore_files: int = Field(default=5, ge=0, le=20)
    attachment_budget_ratio: float = Field(default=0.1, gt=0, le=0.5)

    def to_engine(self) -> CompactionSpec:
        return CompactionSpec(**self.model_dump())


class SubAgentSpecIn(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    description: str = Field(default="", max_length=1024)
    system_prompt: str = Field(default="", max_length=100_000)
    model: ModelSpecIn
    tool_names: list[str] = Field(default_factory=list)
    #: 子智能体自己的技能。拷进**子会话自己的** skills 前缀 —— workspace 是
    #: 共享挂载的，技能不是（detail/subagent.html §03）。
    skills: list[SkillRefIn] = Field(default_factory=list, max_length=32)
    #: persistent = 持有一个子会话，第二次委派恢复上次的上下文（默认）。
    #: ephemeral  = 每次新建、跑完归档，因此可以并行。
    session_mode: SessionMode = "persistent"
    #: 子会话的压缩配置。None = 继承主 agent 的。
    compaction: CompactionSpecIn | None = None
    #: 子智能体自己的执行形态 —— native 主 agent 可以委派给 acp 子智能体。
    kind: Literal["native", "cli"] = "native"
    cli: CliSpecIn | None = None
    #: 见 AgentSpecIn.mcp_tool_digests
    mcp_tool_digests: dict[str, str] = Field(default_factory=dict)
    mcp_drift_policy: McpDriftPolicy = "warn"
    #: 这份配置是从哪个智能体**物化**来的，仅供编辑器展示来源。
    #:
    #: ★ 存的是拷贝而不是活引用：spec 是版本快照，run 绑 agent_version_id
    #:   才能回答"当时用的哪份配置"（§5.4）。若这里存 id 在执行时解引用，
    #:   来源智能体一改，所有历史 run 的含义就跟着变了。
    #:   因此它不进 to_engine —— engine 永远只看到物化后的副本。
    source_agent_id: UUID | None = None

    def to_engine(self) -> SubAgentSpec:
        return SubAgentSpec(
            name=self.name,
            description=self.description,
            system_prompt=self.system_prompt,
            model=self.model.to_engine(),
            tool_names=tuple(self.tool_names),
            skills=tuple(s.to_engine() for s in self.skills),
            session_mode=self.session_mode,
            compaction=self.compaction.to_engine() if self.compaction else None,
            kind=self.kind,
            cli=self.cli.to_engine() if self.cli else None,
            mcp_tool_digests=dict(self.mcp_tool_digests),
            mcp_drift_policy=self.mcp_drift_policy,
        )


class LimitSpecIn(BaseModel):
    max_steps: int = Field(default=40, gt=0)
    timeout_s: int = Field(default=300, gt=0)
    max_total_tokens: int = Field(default=500_000, gt=0)
    tool_concurrency: int = Field(default=4, gt=0)
    # ★ require_approval_for 已删除（问不问人改由审批模式决定，见 ApprovalSpecIn）。
    #   历史快照里带着它也能照常读：pydantic 默认忽略多余字段，再保存时自然丢掉

    def to_engine(self) -> LimitSpec:
        return LimitSpec(
            max_steps=self.max_steps,
            timeout_s=self.timeout_s,
            max_total_tokens=self.max_total_tokens,
            tool_concurrency=self.tool_concurrency,
        )


class ApprovalSpecIn(BaseModel):
    """审批模式的默认值与允许范围（doc/native-approval-mode-design.html）。

    快照纪律：字段都有默认值 —— 历史快照没有这一段，按「默认自动、允许全部」处理（D8）。
    """

    default_mode: ApprovalMode = "auto"
    allowed_modes: list[ApprovalMode] = Field(default_factory=lambda: list(APPROVAL_MODES))

    def to_engine(self) -> ApprovalSpec:
        # 按严格程度排好、去重：前端与判定都依赖这个顺序
        allowed = tuple(m for m in APPROVAL_MODES if m in self.allowed_modes)
        return ApprovalSpec(default_mode=self.default_mode, allowed_modes=allowed)


class CliSpecIn(BaseModel):
    """acp agent 的 CLI 形态。快照纪律：除 cli_type 外都要有默认值。"""

    cli_type: str = Field(min_length=1, max_length=64)
    adapter: str = Field(default="", max_length=512)
    image: str = Field(default="", max_length=256)
    #: CLI 的权限模式。默认 auto；不提供 bypass（见 domain/spec.py::PermissionMode）
    permission_mode: PermissionMode = "auto"
    #: 运行位置：会话 Pod，或使用者自己的电脑（本机 CLI 方案 §2.1）。建智能体时定下，之后不能改
    placement: CliPlacement = "pod"
    #: 本机 CLI 的默认项目地址（如 ~/atlas-projects）
    default_project_dir: str = Field(default="", max_length=512)
    #: 本机 CLI 的模型来源：平台模型，或电脑上 CLI 自己的登录
    model_source: CliModelSource = "platform"

    def to_engine(self) -> CliSpec:
        return CliSpec(
            cli_type=self.cli_type,
            adapter=self.adapter,
            image=self.image,
            permission_mode=self.permission_mode,
            placement=self.placement,
            default_project_dir=self.default_project_dir.strip(),
            model_source=self.model_source,
        )


class SandboxSpecIn(BaseModel):
    """native 的 Shell 沙箱（见 domain/spec.py::SandboxSpec）。快照纪律：字段都有默认值。"""

    #: 空 = 平台默认镜像
    image: str = Field(default="", max_length=256)
    profile: SandboxProfile = "strict"

    def to_engine(self) -> SandboxSpec:
        return SandboxSpec(image=self.image.strip(), profile=self.profile)


class KnowledgeSpecIn(BaseModel):
    """智能体能查的知识：选定的几个知识集（set_ids），或使用者能读的全部知识集。

    ★ 知识集归知识库服务（名称、介绍、里面的库由维护人定），这里只记选了哪些。
    ★ 快照纪律：旧快照有两种 ——
      · 知识集之前：{dataset_ids, mode, scope, top_k, score_threshold, rerank}
      · 知识集在智能体里定义时：{sets: [{name, description, dataset_ids, scope, …}]}
      旧字段只读入、不写出（exclude）。知识库迁移 k0008 给每个库建了一个**同 id** 的知识集，
      所以旧的库 id 原样就是知识集 id；旧配置里有「使用者能读的全部」的，读成全部知识集。
    """

    scope: Literal["selected", "all_readable"] = "selected"
    set_ids: list[str] = Field(default_factory=list, max_length=MAX_KNOWLEDGE_SETS)
    # ── 旧字段：不进接口文档（SkipJsonSchema），也不写出（exclude）
    sets: SkipJsonSchema[list[dict[str, Any]]] = Field(default_factory=list, exclude=True)
    dataset_ids: SkipJsonSchema[list[str]] = Field(default_factory=list, exclude=True)
    mode: SkipJsonSchema[str] = Field(default="tool", exclude=True)
    top_k: SkipJsonSchema[int] = Field(default=4, exclude=True)
    score_threshold: SkipJsonSchema[float | None] = Field(default=None, exclude=True)
    rerank: SkipJsonSchema[bool] = Field(default=False, exclude=True)

    @model_validator(mode="after")
    def _from_legacy(self) -> KnowledgeSpecIn:
        if self.scope == "all_readable":
            self.set_ids = []
            return self
        if self.set_ids:
            self.set_ids = list(dict.fromkeys(self.set_ids))
            return self
        if any(s.get("scope") == "all_readable" for s in self.sets):
            self.scope = "all_readable"
            return self
        legacy = [*self.dataset_ids, *(d for s in self.sets for d in s.get("dataset_ids") or [])]
        # 旧配置最多 10 个知识集 × 20 个库：超出新上限的截掉（编辑器会提示重新选）
        self.set_ids = list(dict.fromkeys(str(d) for d in legacy))[:MAX_KNOWLEDGE_SETS]
        return self

    def selected_set_ids(self) -> list[str]:
        """选定的知识集（「使用者能读的全部」为空）：保存时校验、身份页签用。"""
        return self.set_ids if self.scope == "selected" else []

    def to_engine(self) -> KnowledgeSpec:
        return KnowledgeSpec(scope=self.scope, set_ids=tuple(self.selected_set_ids()))


#: 推荐问题最多几条、每条最多几个字：首页一行放得下
MAX_SUGGESTED_QUESTIONS = 6
SUGGESTED_QUESTION_CHARS = 60


def _tidy_questions(value: list[str]) -> list[str]:
    """去掉空的和重复的：编辑器里刚加、还没填的那一条也会随草稿一起存。"""
    return list(dict.fromkeys(q for v in value if (q := v.strip())))


SuggestedQuestions = Annotated[
    list[Annotated[str, Field(max_length=SUGGESTED_QUESTION_CHARS)]],
    Field(max_length=MAX_SUGGESTED_QUESTIONS),
    AfterValidator(_tidy_questions),
]


class AgentSpecIn(BaseModel):
    """agent_version.spec 的请求形态。slug / name 由 agent 行提供，不在这里重复。

    ★ 快照纪律：新字段必须有默认值 —— agent_version.spec 是历史数据，
      加必填会让所有历史快照反序列化失败。守卫见
      tests/test_spec_snapshots.py。
    """

    system_prompt: str = Field(default="", max_length=100_000)
    model: ModelSpecIn
    tool_names: list[str] = Field(default_factory=list)
    subagents: list[SubAgentSpecIn] = Field(default_factory=list, max_length=20)
    #: 默认空列表 —— 历史快照没有这个字段，反序列化照常
    skills: list[SkillRefIn] = Field(default_factory=list, max_length=32)
    limits: LimitSpecIn = Field(default_factory=LimitSpecIn)
    compaction: CompactionSpecIn = Field(default_factory=CompactionSpecIn)
    #: 默认 native —— 历史快照没有这两个字段，反序列化照常
    kind: Literal["native", "cli"] = "native"
    cli: CliSpecIn | None = None
    #: 保存时记录的 MCP 工具定义指纹 {mcp:server:tool → digest}。
    #: ★ 服务端填写（AgentService），请求里传来的值会被覆盖 —— 指纹的意义是
    #:   「保存那一刻实际看到的定义」，不能由客户端声称。
    mcp_tool_digests: dict[str, str] = Field(default_factory=dict)
    #: 定义漂移时：warn = 提示后照常用；block = 该工具不装（技能 / MCP 设计 §9）
    mcp_drift_policy: McpDriftPolicy = "warn"
    #: 绑定的知识库（默认不绑定 —— 历史快照没有这个字段）
    knowledge: KnowledgeSpecIn = Field(default_factory=KnowledgeSpecIn)
    #: 审批模式（默认自动、允许全部 —— 历史快照没有这个字段）。
    #: ★ 原先「勾了 bash 强制 execute 进必审列表」的校验已删除：命令执行由审批模式管 ——
    #:   手动请示、自动交判断器、规划拦下，都在中间件里强制执行，不靠提示词（设计 D7）
    approval: ApprovalSpecIn = Field(default_factory=ApprovalSpecIn)
    #: native 的 Shell 沙箱（默认平台镜像、strict 档 —— 历史快照没有这个字段）
    sandbox: SandboxSpecIn = Field(default_factory=SandboxSpecIn)
    #: 浏览器能力（默认关 —— 历史快照没有这个字段）：开了就换浏览器镜像、带浏览器技能，
    #: 能不能开在保存时判（browser/host.py::check_browser）
    browser: bool = False
    #: 看图工具 inspect_screenshot（默认开 —— 历史快照没有这个字段）：主模型能看图时才装
    inspect_screenshot: bool = True
    #: 推荐问题：首页选中它时显示，点一下填进输入框（默认没有 —— 历史快照没有这个字段）。
    #: 只给界面用，不进 to_engine
    suggested_questions: SuggestedQuestions = Field(default_factory=list)

    @property
    def uses_device(self) -> bool:
        """自己或某个子智能体是本机 CLI（跑在使用者的电脑上）。"""
        clis = [self.cli, *(s.cli for s in self.subagents)]
        return any(c is not None and c.placement == "device" for c in clis)

    def to_engine(self, *, slug: str, name: str) -> AgentSpec:
        return AgentSpec(
            slug=slug,
            name=name,
            system_prompt=self.system_prompt,
            model=self.model.to_engine(),
            tool_names=tuple(self.tool_names),
            subagents=tuple(s.to_engine() for s in self.subagents),
            skills=tuple(s.to_engine() for s in self.skills),
            limits=self.limits.to_engine(),
            compaction=self.compaction.to_engine(),
            kind=self.kind,
            cli=self.cli.to_engine() if self.cli else None,
            mcp_tool_digests=dict(self.mcp_tool_digests),
            mcp_drift_policy=self.mcp_drift_policy,
            knowledge=self.knowledge.to_engine(),
            approval=self.approval.to_engine(),
            sandbox=self.sandbox.to_engine(),
            browser=self.browser,
            inspect_screenshot=self.inspect_screenshot,
        )


class AgentCreate(BaseModel):
    slug: str = Field(pattern=SLUG_PATTERN)
    name: str = Field(min_length=1, max_length=128)
    description: str = Field(default="", max_length=2048)
    avatar_key: str = Field(default="general", max_length=32)
    spec: AgentSpecIn
    #: 创建时选；界面必选（默认选中 user）。接口缺省 user，已有调用方（TeamFlow、评测）不受影响
    auth_subject: AuthSubject = "user"


class AgentUpdate(BaseModel):
    """PATCH 语义：保存即产生新版本，不做原地更新（文档 §11.1 / §5.4）。

    slug 创建后不可改 —— 它是 API 引用键。
    """

    name: str | None = Field(default=None, min_length=1, max_length=128)
    description: str | None = Field(default=None, max_length=2048)
    avatar_key: str | None = Field(default=None, max_length=32)
    spec: AgentSpecIn | None = None

    @field_validator("*")
    @classmethod
    def _at_least_something(cls, v: Any) -> Any:
        return v


class AgentStatusUpdate(BaseModel):
    status: AgentStatus


class AuthSubjectUpdate(BaseModel):
    auth_subject: AuthSubject


class DigitalEmployeeOut(BaseModel):
    id: UUID
    account: str | None = None
    name: str | None = None
    status: UserStatus | None = None
    owner_id: UUID | None = None


class KnowledgeAccessOut(BaseModel):
    """选定的一个知识集。"""

    id: str
    name: str | None = None
    #: 按这个 Agent 的权限类型判：以 Agent 为权限 = 数字员工能不能用（其中至少有一个库能读）；
    #: 以人为权限 = 不适用（None）
    readable: bool | None = None


class AgentIdentityOut(BaseModel):
    """「身份」页签（数字员工设计 §6.1）：数字员工、权限类型、有效权限摘要。"""

    auth_subject: AuthSubject
    digital_employee: DigitalEmployeeOut | None = None
    #: Agent 选了哪些知识集、按权限类型能不能用（以人为权限时因人而异，readable 为空）
    knowledge: list[KnowledgeAccessOut] = []
    notices: list[str] = []


class GrantSubject(BaseModel):
    type: Literal["user", "dept"]
    id: str


class AgentGrantCreate(BaseModel):
    level: GrantLevel
    subjects: list[GrantSubject] = Field(min_length=1)
    include_sub: bool = True


class AgentGrantPatch(BaseModel):
    level: GrantLevel | None = None
    include_sub: bool | None = None


class DefaultAgentIn(BaseModel):
    #: None = 取消默认
    agent_id: UUID | None = None


class DefaultAgentOut(BaseModel):
    agent_id: UUID | None = None


def filled_spec(raw: dict[str, Any] | None) -> dict[str, Any] | None:
    """存的 spec → 补齐默认值再给出去：旧快照没有后加的字段，默认值只在这里（AgentSpecIn）有一份，
    前端不用再各写一份去补。历史上存进去、现在读不进来的原样给。"""
    if raw is None:
        return None
    try:
        return AgentSpecIn.model_validate(raw).model_dump(mode="json")
    except ValidationError:
        return raw


class AgentVersionOut(BaseModel):
    """历史版本列表里的一条：不带配置，看某一版的配置用 AgentVersionDetailOut。"""

    id: UUID
    version: int
    created_at: datetime
    #: 发布时写的「这次改了什么」
    note: str = ""


class AgentVersionDetailOut(AgentVersionOut):
    spec: dict[str, Any]

    _fill = field_validator("spec")(filled_spec)


class AgentDraftIn(BaseModel):
    """编辑器自动保存的草稿：只校验结构，引用与引擎规则留到发布时校验。"""

    spec: AgentSpecIn
    #: 编辑器载入时（或上次保存后）的编辑版本 draft_rev：对不上 409 draft_conflict。不给 = 不核对
    rev: int | None = None


class AgentDraftOut(BaseModel):
    #: 保存后的编辑版本：下次保存、发布时带上
    rev: int


class AgentEditorOut(BaseModel):
    user_id: UUID
    name: str
    #: 多少秒前还在（最近一次心跳）
    seen_s: int


class AgentEditorsOut(BaseModel):
    """除了自己，还有谁开着这个智能体的编辑器。"""

    editors: list[AgentEditorOut]


class AgentPublishIn(BaseModel):
    #: 这次改了什么（可选）
    note: str = Field(default="", max_length=500)
    #: 同 AgentDraftIn.rev：发布的是自己看到的那份
    rev: int | None = None


class SubAgentBriefOut(BaseModel):
    """委派给谁：卡片上显示「→ claude-code · Auto」。"""

    name: str
    kind: AgentKind
    #: CLI 智能体才有
    permission_mode: PermissionMode | None = None
    placement: CliPlacement | None = None


class AgentOut(BaseModel):
    id: UUID
    slug: str
    name: str
    description: str
    avatar_key: str
    status: AgentStatus
    version: int
    # 列表页要展示的摘要，避免前端为每张卡片再拉一次 spec
    model: str
    tool_count: int
    subagent_count: int
    kind: AgentKind = "native"
    #: CLI 智能体跑在哪：pod | device（本机 CLI）；native 为空
    placement: CliPlacement | None = None
    #: 内置工具数（不含 mcp:*）
    builtin_tool_count: int = 0
    skill_count: int = 0
    #: 引用的 MCP server（去重，按名排序）
    mcp_servers: list[str] = []
    subagents: list[SubAgentBriefOut] = []
    #: 权限类型（数字员工设计 §7.1）
    auth_subject: AuthSubject = "user"
    digital_employee_uid: UUID | None = None
    created_at: datetime
    updated_at: datetime
    #: 当前主体对它的有效级别：前端据此决定能不能编辑、共享
    my_level: LevelName | None = None
    #: 是不是我创建的（列表的「我创建的 / 共享给我的」）
    mine: bool = False
    #: 创建者姓名
    owner_name: str | None = None
    #: 我最近一次用它的时间（我的会话里最近的更新）
    last_used_at: datetime | None = None
    #: 有没有未发布的修改
    has_draft: bool = False
    #: 会读写工作目录（勾了读写文件、执行命令，或 CLI 智能体）：新对话才让选「在哪个文件夹里工作」
    uses_workspace: bool = False


class AgentDetailOut(AgentOut):
    spec: dict[str, Any]
    #: 未发布的修改（编辑器打开时用它；None = 和当前版本一样）
    draft_spec: dict[str, Any] | None = None
    draft_updated_at: datetime | None = None
    #: 编辑版本：保存草稿、发布、放弃修改时带上（多人同时编辑不互相覆盖）
    draft_rev: int = 0

    _fill = field_validator("spec", "draft_spec")(filled_spec)


class AgentListOut(BaseModel):
    data: list[AgentOut]
    next_cursor: str | None = None


#: 批量接口一次最多几个智能体
AGENT_BATCH_MAX = 200


class AgentBatchIn(BaseModel):
    ids: list[UUID] = Field(max_length=AGENT_BATCH_MAX)


class AgentBriefOut(AgentOut):
    """按 id 批量取：列表上的摘要，再带上技能名（业务系统的卡片上显示）。"""

    skills: list[str] = []


class AgentBatchOut(BaseModel):
    #: 看不到的、不存在的不在里面
    data: list[AgentBriefOut]


class AgentShareUseIn(BaseModel):
    """让这些人都能用这些智能体。"""

    agent_ids: list[UUID] = Field(min_length=1, max_length=AGENT_BATCH_MAX)
    user_ids: list[UUID] = Field(min_length=1, max_length=500)


class AgentShareUseOut(BaseModel):
    #: 这次补了几条授权（已经有的不算）
    granted: int


class AgentVersionListOut(BaseModel):
    data: list[AgentVersionOut]
    #: 这一页最早的版本号
    next_cursor: int | None = None
