from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from typing import Any, Literal

from atlas_engine.contracts import APPROVAL_MODES, ApprovalMode, InvalidSpec
from atlas_engine.contracts.tool_names import ASK_USER_QUESTION, CLI_BUILTIN_TOOLS, SUBAGENT_TOOL

Provider = Literal["anthropic", "openai"]


@dataclass(frozen=True)
class ModelSpec:
    model: str
    provider: Provider = "anthropic"
    params: Mapping[str, Any] = field(default_factory=dict)
    max_output_tokens: int = 16_384
    prompt_cache: bool = True

    def validate(self) -> None:
        if self.max_output_tokens <= 0:
            raise InvalidSpec("max_output_tokens 必须为正数")


def resolve_summarizer_model(configured: str | None, agent_model: str) -> str:
    return configured or agent_model


@dataclass(frozen=True)
class CompactionSpec:
    enabled: bool = True
    trigger_ratio: float = 0.8
    target_ratio: float = 0.40
    keep_recent_turns: int = 3
    summarizer_model: str = ""
    clear_ratio: float = 0.6
    warn_ratio: float = 0.9
    keep_recent_tool_results: int = 5
    restore_files: int = 5
    attachment_budget_ratio: float = 0.1

    def validate(self) -> None:
        if not 0 < self.target_ratio < self.trigger_ratio < 1:
            raise InvalidSpec(
                "必须满足 0 < target_ratio < trigger_ratio < 1（一次压够，避免抖动击穿缓存）"
            )
        if not 0 < self.clear_ratio <= self.trigger_ratio <= self.warn_ratio < 1:
            raise InvalidSpec("必须满足 0 < clear_ratio ≤ trigger_ratio ≤ warn_ratio < 1")
        if self.keep_recent_turns < 1:
            raise InvalidSpec("keep_recent_turns 至少为 1")
        if self.keep_recent_tool_results < 0 or self.restore_files < 0:
            raise InvalidSpec("keep_recent_tool_results / restore_files 不能为负")
        if not 0 < self.attachment_budget_ratio <= 0.5:
            raise InvalidSpec("attachment_budget_ratio 须在 (0, 0.5] 之间")


@dataclass(frozen=True)
class LimitSpec:
    max_steps: int = 40
    timeout_s: int = 300
    max_total_tokens: int = 500_000
    tool_concurrency: int = 4


@dataclass(frozen=True)
class ApprovalSpec:
    default_mode: ApprovalMode = "auto"
    allowed_modes: tuple[ApprovalMode, ...] = APPROVAL_MODES

    def validate(self) -> None:
        unknown = [m for m in self.allowed_modes if m not in APPROVAL_MODES]
        if unknown or not self.allowed_modes:
            raise InvalidSpec(
                "allowed_modes 至少要有一个，且只能取 plan / manual / auto", modes=unknown
            )
        if self.default_mode not in self.allowed_modes:
            raise InvalidSpec(
                "默认审批模式必须在允许的模式里",
                default_mode=self.default_mode,
                allowed_modes=list(self.allowed_modes),
            )
        if not self.execution_modes():
            raise InvalidSpec("只允许规划模式时计划无法执行，至少再允许手动或自动")

    def resolve(self, requested: str | None) -> ApprovalMode:
        for mode in self.allowed_modes:
            if mode == requested:
                return mode
        return self.default_mode

    def execution_modes(self) -> tuple[ApprovalMode, ...]:
        return tuple(m for m in self.allowed_modes if m != "plan")


@dataclass(frozen=True)
class SkillRefSpec:
    slug: str
    version: int


AgentKind = Literal["native", "cli"]


PermissionMode = Literal["manual", "accept_edits", "auto", "plan"]

ACP_MODE_ID: dict[str, str] = {
    "manual": "default",
    "accept_edits": "acceptEdits",
    "auto": "auto",
    "plan": "plan",
}
PLATFORM_MODE: dict[str, str] = {v: k for k, v in ACP_MODE_ID.items()}

_ACP_STRICTNESS: tuple[PermissionMode, ...] = ("auto", "accept_edits", "manual", "plan")
ACP_MODE_FOR_APPROVAL: dict[str, PermissionMode] = {
    "plan": "plan",
    "manual": "manual",
    "auto": "auto",
}


def acp_permission_mode(cli_mode: PermissionMode, parent_mode: str | None) -> PermissionMode:
    inherited = ACP_MODE_FOR_APPROVAL.get(parent_mode) if parent_mode else None
    if inherited is None:
        return cli_mode
    return max(cli_mode, inherited, key=_ACP_STRICTNESS.index)


CliPlacement = Literal["pod", "device"]
CliModelSource = Literal["platform", "local_login"]


@dataclass(frozen=True)
class CliSpec:
    cli_type: str
    adapter: str = ""
    image: str = ""
    permission_mode: PermissionMode = "auto"
    placement: CliPlacement = "pod"
    default_project_dir: str = ""
    model_source: CliModelSource = "platform"

    @property
    def on_device(self) -> bool:
        return self.placement == "device"

    def validate(self) -> None:
        if not self.on_device:
            if self.model_source != "platform":
                raise InvalidSpec("会话 Pod 里的 CLI 没有本机登录：模型来源只能是平台模型")
            return
        if self.image:
            raise InvalidSpec("本机 CLI 不用镜像：用的是电脑上装好的 CLI", image=self.image)
        project = PurePosixPath(self.default_project_dir.strip() or ".")
        if project == PurePosixPath("."):
            raise InvalidSpec("本机 CLI 要配默认项目地址（如 ~/atlas-projects）")
        if not (project.is_absolute() or project.parts[0] == "~") or ".." in project.parts:
            raise InvalidSpec(
                "默认项目地址要写成绝对路径或 ~/ 下的路径，不能含 ..",
                default_project_dir=self.default_project_dir,
            )


SandboxProfile = Literal["strict", "bench"]


@dataclass(frozen=True)
class SandboxSpec:
    image: str = ""
    profile: SandboxProfile = "strict"
    browser: bool = False


SessionMode = Literal["persistent", "ephemeral"]

McpDriftPolicy = Literal["warn", "block"]


@dataclass(frozen=True)
class SubAgentSpec:
    name: str
    description: str
    system_prompt: str
    model: ModelSpec
    tool_names: tuple[str, ...] = ()
    skills: tuple[SkillRefSpec, ...] = ()
    session_mode: SessionMode = "persistent"
    compaction: CompactionSpec | None = None
    kind: AgentKind = "native"
    cli: CliSpec | None = None
    mcp_tool_digests: Mapping[str, str] = field(default_factory=dict)
    mcp_drift_policy: McpDriftPolicy = "warn"


KnowledgeScope = Literal["selected", "all_readable"]

MAX_KNOWLEDGE_SETS = 10


@dataclass(frozen=True)
class KnowledgeSpec:
    scope: KnowledgeScope = "selected"
    set_ids: tuple[str, ...] = ()

    @property
    def enabled(self) -> bool:
        return self.scope == "all_readable" or bool(self.set_ids)

    def validate(self) -> None:
        if self.scope == "selected" and len(self.set_ids) > MAX_KNOWLEDGE_SETS:
            raise InvalidSpec(f"一个智能体最多选 {MAX_KNOWLEDGE_SETS} 个知识集")


@dataclass(frozen=True)
class AgentSpec:
    slug: str
    name: str
    system_prompt: str
    model: ModelSpec
    tool_names: tuple[str, ...] = ()
    subagents: tuple[SubAgentSpec, ...] = ()
    skills: tuple[SkillRefSpec, ...] = ()
    limits: LimitSpec = field(default_factory=LimitSpec)
    compaction: CompactionSpec = field(default_factory=CompactionSpec)
    kind: AgentKind = "native"
    cli: CliSpec | None = None
    mcp_tool_digests: Mapping[str, str] = field(default_factory=dict)
    mcp_drift_policy: McpDriftPolicy = "warn"
    knowledge: KnowledgeSpec = field(default_factory=KnowledgeSpec)
    approval: ApprovalSpec = field(default_factory=ApprovalSpec)
    sandbox: SandboxSpec = field(default_factory=SandboxSpec)
    browser: bool = False
    inspect_screenshot: bool = True

    def subagent(self, name: str) -> SubAgentSpec | None:
        for sub in self.subagents:
            if sub.name == name:
                return sub
        return None

    def validate(self) -> None:
        self.model.validate()
        self.compaction.validate()
        self.knowledge.validate()
        self.approval.validate()
        if self.kind == "cli" and self.cli is None:
            raise InvalidSpec("kind='cli' 必须提供 cli（cli_type / adapter / image）")
        if self.cli is not None:
            self.cli.validate()
        if self.kind == "cli" and self.sandbox != SandboxSpec():
            raise InvalidSpec("acp agent 不用 sandbox 配置：Pod 镜像在 cli.image 里配")
        if self.kind == "cli" and any(
            not name.startswith("mcp:") and name not in CLI_BUILTIN_TOOLS
            for name in self.tool_names
        ):
            raise InvalidSpec(
                "acp agent 只能配 mcp:* 工具和图表；文件与命令工具由 CLI 自带",
                tool_names=sorted(self.tool_names),
            )
        for sub in self.subagents:
            sub.model.validate()
        names = [s.name for s in self.subagents]
        if len(names) != len(set(names)):
            raise InvalidSpec("子智能体名称必须唯一", names=names)
        if self.kind == "cli" and self.subagents:
            raise InvalidSpec(
                "acp agent 不能配置子智能体：task 工具装在图上，而 acp 不建图。"
                "要让 CLI 调别的东西，用 mcp:* ",
                subagents=[s.name for s in self.subagents],
            )
        for sub in self.subagents:
            if sub.kind == "cli" and sub.cli is None:
                raise InvalidSpec(
                    f"子智能体 {sub.name!r} 的 kind='cli' 但缺少 cli 配置",
                    subagent=sub.name,
                )
            if sub.cli is not None:
                sub.cli.validate()


def spec_for_subagent(parent: AgentSpec, name: str) -> AgentSpec:
    sub = parent.subagent(name)
    if sub is None:
        raise InvalidSpec(
            f"智能体 {parent.slug!r} 没有名为 {name!r} 的子智能体",
            agent=parent.slug,
            subagent=name,
        )
    native = sub.kind == "native"
    tool_names = tuple(name for name in sub.tool_names if name != ASK_USER_QUESTION)
    if native and SUBAGENT_TOOL not in tool_names:
        tool_names = (*tool_names, SUBAGENT_TOOL)
    return AgentSpec(
        slug=f"{parent.slug}/{sub.name}",
        name=sub.name,
        system_prompt=sub.system_prompt,
        model=sub.model,
        tool_names=tool_names,
        subagents=parent.subagents if native else (),
        skills=sub.skills,
        limits=parent.limits,
        compaction=sub.compaction or parent.compaction,
        kind=sub.kind,
        cli=sub.cli,
        mcp_tool_digests=sub.mcp_tool_digests,
        mcp_drift_policy=sub.mcp_drift_policy,
        approval=parent.approval,
        sandbox=parent.sandbox if native else SandboxSpec(),
        browser=parent.browser if native else False,
        inspect_screenshot=parent.inspect_screenshot,
    )
