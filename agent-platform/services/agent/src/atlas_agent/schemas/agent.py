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

from ..i18n import t
from ..providers.llm.model_platform import ParamValue

AgentStatus = Literal["draft", "enabled", "archived"]
AuthSubject = Literal["user", "agent"]
SessionMode = Literal["persistent", "ephemeral"]


class AgentArchivedOut(TypedDict):
    archived: Literal[True]
    archived_threads: int


SLUG_PATTERN = r"^[a-z][a-z0-9-]{1,62}[a-z0-9]$"


_LEGACY_MODEL_FIELDS = ("effort", "thinking", "temperature")


class ModelSpecIn(BaseModel):
    model: str
    provider: Literal["anthropic", "openai"] = "anthropic"
    params: dict[str, ParamValue] = Field(default_factory=dict, max_length=50)
    max_output_tokens: int = Field(default=16_384, gt=0)
    prompt_cache: bool = True

    @model_validator(mode="before")
    @classmethod
    def _legacy_fields(cls, data: Any) -> Any:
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
        if not isinstance(value, dict):
            return value
        kept = {k: v for k, v in value.items() if v is not None}
        for key, item in kept.items():
            if not isinstance(item, str | int | float | bool) or len(key) > 64:
                raise ValueError(t("model.badParam", key=key))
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
        if self.version is None:
            raise InvalidSpec(t("skill.notPinned", slug=self.slug), skill=self.slug)
        return SkillRefSpec(slug=self.slug, version=self.version)


class CompactionSpecIn(BaseModel):
    enabled: bool = True
    trigger_ratio: float = Field(default=0.8, gt=0, lt=1)
    target_ratio: float = Field(default=0.40, gt=0, lt=1)
    keep_recent_turns: int = Field(default=3, ge=1)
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
    skills: list[SkillRefIn] = Field(default_factory=list, max_length=32)
    session_mode: SessionMode = "persistent"
    compaction: CompactionSpecIn | None = None
    kind: Literal["native", "cli"] = "native"
    cli: CliSpecIn | None = None
    mcp_tool_digests: dict[str, str] = Field(default_factory=dict)
    mcp_drift_policy: McpDriftPolicy = "warn"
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
        allowed = tuple(m for m in APPROVAL_MODES if m in self.allowed_modes)
        return ApprovalSpec(default_mode=self.default_mode, allowed_modes=allowed)


class CliSpecIn(BaseModel):
    """acp agent 的 CLI 形态。快照纪律：除 cli_type 外都要有默认值。"""

    cli_type: str = Field(min_length=1, max_length=64)
    adapter: str = Field(default="", max_length=512)
    image: str = Field(default="", max_length=256)
    permission_mode: PermissionMode = "auto"
    placement: CliPlacement = "pod"
    default_project_dir: str = Field(default="", max_length=512)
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
        self.set_ids = list(dict.fromkeys(str(d) for d in legacy))[:MAX_KNOWLEDGE_SETS]
        return self

    def selected_set_ids(self) -> list[str]:
        return self.set_ids if self.scope == "selected" else []

    def to_engine(self) -> KnowledgeSpec:
        return KnowledgeSpec(scope=self.scope, set_ids=tuple(self.selected_set_ids()))


MAX_SUGGESTED_QUESTIONS = 6
SUGGESTED_QUESTION_CHARS = 60


def _tidy_questions(value: list[str]) -> list[str]:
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
    skills: list[SkillRefIn] = Field(default_factory=list, max_length=32)
    limits: LimitSpecIn = Field(default_factory=LimitSpecIn)
    compaction: CompactionSpecIn = Field(default_factory=CompactionSpecIn)
    kind: Literal["native", "cli"] = "native"
    cli: CliSpecIn | None = None
    mcp_tool_digests: dict[str, str] = Field(default_factory=dict)
    mcp_drift_policy: McpDriftPolicy = "warn"
    knowledge: KnowledgeSpecIn = Field(default_factory=KnowledgeSpecIn)
    approval: ApprovalSpecIn = Field(default_factory=ApprovalSpecIn)
    sandbox: SandboxSpecIn = Field(default_factory=SandboxSpecIn)
    browser: bool = False
    inspect_screenshot: bool = True
    auto_select: bool | None = Field(
        default=None,
        description="自动选用其他有权用的技能和工具；"
        "空 = 按访问资料的身份：使用者的身份开，智能体自己的身份关",
    )
    suggested_questions: SuggestedQuestions = Field(default_factory=list)

    @property
    def uses_device(self) -> bool:
        clis = [self.cli, *(s.cli for s in self.subagents)]
        return any(c is not None and c.placement == "device" for c in clis)

    def selects_automatically(self, auth_subject: str) -> bool:
        if self.kind != "native":
            return False
        return auth_subject == "user" if self.auto_select is None else self.auto_select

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
    readable: bool | None = None


class AgentIdentityOut(BaseModel):
    """「身份」页签（数字员工设计 §6.1）：数字员工、权限类型、有效权限摘要。"""

    auth_subject: AuthSubject
    digital_employee: DigitalEmployeeOut | None = None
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
    agent_id: UUID | None = None


class DefaultAgentOut(BaseModel):
    agent_id: UUID | None = None


def filled_spec(raw: dict[str, Any] | None) -> dict[str, Any] | None:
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
    note: str = ""


class AgentVersionDetailOut(AgentVersionOut):
    spec: dict[str, Any]

    _fill = field_validator("spec")(filled_spec)


class AgentDraftIn(BaseModel):
    """编辑器自动保存的草稿：只校验结构，引用与引擎规则留到发布时校验。"""

    spec: AgentSpecIn
    rev: int | None = None


class AgentDraftOut(BaseModel):
    rev: int


class AgentEditorOut(BaseModel):
    user_id: UUID
    name: str
    seen_s: int


class AgentEditorsOut(BaseModel):
    """除了自己，还有谁开着这个智能体的编辑器。"""

    editors: list[AgentEditorOut]


class AgentPublishIn(BaseModel):
    note: str = Field(default="", max_length=500)
    rev: int | None = None


class SubAgentBriefOut(BaseModel):
    """委派给谁：卡片上显示「→ claude-code · Auto」。"""

    name: str
    kind: AgentKind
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
    model: str
    tool_count: int
    subagent_count: int
    kind: AgentKind = "native"
    placement: CliPlacement | None = None
    builtin_tool_count: int = 0
    skill_count: int = 0
    mcp_servers: list[str] = []
    subagents: list[SubAgentBriefOut] = []
    auth_subject: AuthSubject = "user"
    digital_employee_uid: UUID | None = None
    created_at: datetime
    updated_at: datetime
    my_level: LevelName | None = None
    mine: bool = False
    owner_name: str | None = None
    last_used_at: datetime | None = None
    has_draft: bool = False
    uses_workspace: bool = False


class AgentDetailOut(AgentOut):
    spec: dict[str, Any]
    draft_spec: dict[str, Any] | None = None
    draft_updated_at: datetime | None = None
    draft_rev: int = 0

    _fill = field_validator("spec", "draft_spec")(filled_spec)


class AgentListOut(BaseModel):
    data: list[AgentOut]
    next_cursor: str | None = None


AGENT_BATCH_MAX = 200


class AgentBatchIn(BaseModel):
    ids: list[UUID] = Field(max_length=AGENT_BATCH_MAX)


class AgentBriefOut(AgentOut):
    """按 id 批量取：列表上的摘要，再带上技能名（业务系统的卡片上显示）。"""

    skills: list[str] = []


class AgentBatchOut(BaseModel):
    data: list[AgentBriefOut]


class AgentShareUseIn(BaseModel):
    """让这些人都能用这些智能体。"""

    agent_ids: list[UUID] = Field(min_length=1, max_length=AGENT_BATCH_MAX)
    user_ids: list[UUID] = Field(min_length=1, max_length=500)


class AgentShareUseOut(BaseModel):
    granted: int


class AgentVersionListOut(BaseModel):
    data: list[AgentVersionOut]
    next_cursor: int | None = None
