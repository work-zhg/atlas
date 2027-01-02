from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import TYPE_CHECKING, Any

from atlas_engine.contracts import DEFAULT_WORKDIR, InvalidSpec, ToolEffect
from atlas_engine.contracts.mcp_naming import mcp_calls
from atlas_engine.contracts.tools import ToolSpec
from atlas_engine.kernel.asking import Asker
from atlas_engine.kernel.finish import FinishCheck
from atlas_engine.kernel.gates.base import Gate, GateStack
from atlas_engine.kernel.gates.breaker import BreakerGate
from atlas_engine.kernel.gates.capability import CapabilityGate, search_tool
from atlas_engine.kernel.gates.delegate import Delegate, DelegateGate, task_tool
from atlas_engine.kernel.gates.judge import AutoJudge, JudgeSetup
from atlas_engine.kernel.gates.people import AskGate, TakeoverGate, question_tool, takeover_tool
from atlas_engine.kernel.gates.permission import PermissionGate, exit_plan_mode_tool
from atlas_engine.kernel.gates.shape import ShapeGate
from atlas_engine.kernel.loop import Limits, TurnLoop, budget_notes
from atlas_engine.kernel.opening import OpeningKeeper
from atlas_engine.kernel.page import PageWriter
from atlas_engine.kernel.runner import CallRunner
from atlas_engine.kernel.scheduler import CallScheduler
from atlas_engine.kernel.toolbox import Toolbox
from atlas_engine.kernel.tools.files import FileTools
from atlas_engine.kernel.tools.screen import ScreenTool
from atlas_engine.kernel.tools.shell import ShellTool
from atlas_engine.kernel.tools.todo import TodoTool, todo_notes
from atlas_engine.kernel.turn import Turn
from atlas_engine.runtime.context import ContextPorts, context_gate
from atlas_engine.runtime.prompt import MEMORY_LAYER, PromptParts, prompt_layers
from atlas_engine.runtime.skill_events import SkillLoadTracker
from atlas_engine.runtime.tool_registry import (
    ASK_USER_TOOL,
    FILESYSTEM_TOOL,
    TODO_TOOL,
    TOOL_REGISTRY,
)

if TYPE_CHECKING:
    from atlas_engine.contracts import (
        ApprovalGate,
        FilesystemProtocol,
        SandboxProtocol,
        SkillRef,
        SubAgentSpawner,
    )
    from atlas_engine.contracts.calls import CallRecord
    from atlas_engine.contracts.capability import CapabilityPool
    from atlas_engine.contracts.journal import Journal
    from atlas_engine.contracts.ledger import Entry, Opening
    from atlas_engine.contracts.model import Model
    from atlas_engine.contracts.spec import AgentSpec, SkillRefSpec

__all__ = ["Capabilities", "JudgePort", "TurnBuilder", "TurnStart"]


@dataclass(frozen=True)
class JudgePort:
    setup: Callable[[], Awaitable[JudgeSetup | None]]
    timeout_s: float


@dataclass(frozen=True)
class Capabilities:
    model: Model
    vision_model: Model | None = None
    checker: Model | None = None
    tools: Sequence[ToolSpec] = ()
    pool: CapabilityPool | None = None
    filesystem: FilesystemProtocol | None = None
    sandbox: SandboxProtocol | None = None
    skills: Sequence[SkillRef] = ()
    loadable: Sequence[SkillRefSpec] = ()
    approvals: ApprovalGate | None = None
    judge: JudgePort | None = None
    spawner: SubAgentSpawner | None = None
    context: ContextPorts = field(default_factory=ContextPorts)
    instructions: str | None = None
    memory: str | None = None
    knowledge: str | None = None
    credentials: str | None = None
    workdir: str = DEFAULT_WORKDIR
    today: date | None = None
    language: str | None = None
    redact: Callable[[str], str] | None = None
    yielding: Callable[[], bool] = lambda: False


@dataclass(frozen=True)
class TurnStart:
    run_id: str
    entries: Sequence[Entry]
    calls: Sequence[CallRecord] = ()
    waits: Mapping[str, Any] = field(default_factory=dict)
    decisions: Mapping[str, Any] = field(default_factory=dict)
    state: Mapping[str, Any] = field(default_factory=dict)
    opening: Opening | None = None
    version: str = ""
    approval_mode: str | None = None


class TurnBuilder:
    def __init__(self, *, runner: CallRunner | None = None) -> None:
        self._runner = runner

    def build(
        self, spec: AgentSpec, caps: Capabilities, start: TurnStart, journal: Journal
    ) -> TurnLoop:
        spec.validate()
        traits = caps.model.traits
        limits = Limits(spec.limits.max_steps, spec.limits.max_total_tokens)
        toolbox = Toolbox(
            self._tools(spec, caps), hidden=caps.pool.hidden if caps.pool is not None else None
        )
        permission = PermissionGate(
            toolbox,
            default_mode=spec.approval.default_mode,
            gate=caps.approvals,
            execution_modes=spec.approval.execution_modes(),
            irreversible=TOOL_REGISTRY.irreversible(),
            judge=AutoJudge(caps.judge.setup, timeout_s=caps.judge.timeout_s)
            if caps.judge
            else None,
        )
        refresh = caps.context.refresh_memory
        keeper = OpeningKeeper(
            prompt_layers(spec, _parts(caps)),
            toolbox,
            traits,
            version=start.version,
            mode=permission.mode,
            reminders=[
                budget_notes(limits),
                *([todo_notes] if TODO_TOOL in spec.tool_names else []),
                *caps.context.reminders,
            ],
            refresh={MEMORY_LAYER: refresh} if refresh is not None else None,
        )
        context = context_gate(
            spec,
            caps.context,
            traits,
            regenerable=[tool.name for tool in caps.tools if tool.effect is ToolEffect.READ],
            reopen=keeper.reopened,
        )
        gates = GateStack(
            [
                ShapeGate(toolbox),
                BreakerGate(toolbox, redact=caps.redact),
                *([CapabilityGate(caps.pool)] if caps.pool is not None else []),
                AskGate(caps.approvals),
                TakeoverGate(caps.approvals),
                permission,
                context,
                *self._delegates(spec, caps.spawner),
            ]
        )
        page = PageWriter(
            mcp=mcp_calls(spec.tool_names),
            observe=SkillLoadTracker((*spec.skills, *caps.loadable)).observe,
        )
        opening = keeper.opening(start.opening)
        turn = Turn(
            run_id=start.run_id,
            journal=journal,
            opening=opening,
            traits=traits,
            entries=start.entries,
            calls=start.calls,
            waits=start.waits,
            decisions=start.decisions,
            state=_state(start),
        )
        most = spec.model.max_output_tokens
        return TurnLoop(
            turn,
            asker=Asker(caps.model, page, context, max_output=min(most, traits.max_output or most)),
            scheduler=CallScheduler(
                toolbox,
                gates,
                page,
                runner=self._runner,
                approvals=caps.approvals,
                concurrency=spec.limits.tool_concurrency,
            ),
            gates=gates,
            context=context,
            keeper=keeper,
            page=page,
            finish=FinishCheck(standard=spec.completion, model=caps.checker),
            limits=limits,
            yielding=caps.yielding,
            reopened=opening is not start.opening,
        )

    def _tools(self, spec: AgentSpec, caps: Capabilities) -> list[ToolSpec]:
        tools: list[ToolSpec] = []
        if caps.filesystem is not None and FILESYSTEM_TOOL in spec.tool_names:
            tools.extend(FileTools(caps.filesystem).specs())
        if caps.sandbox is not None:
            tools.append(ShellTool(caps.sandbox).spec())
        if caps.filesystem is not None and caps.vision_model is not None:
            tools.append(ScreenTool(caps.filesystem, caps.vision_model).spec())
        if TODO_TOOL in spec.tool_names:
            tools.append(TodoTool().spec())
        if ASK_USER_TOOL in spec.tool_names:
            tools.append(question_tool())
        if spec.browser and caps.sandbox is not None:
            tools.append(takeover_tool())
        tools.append(exit_plan_mode_tool())
        if caps.pool is not None:
            tools.append(search_tool(caps.pool))
        if spec.subagents:
            tools.append(task_tool(_delegates(spec)))
        return [*tools, *caps.tools]

    def _delegates(self, spec: AgentSpec, spawner: SubAgentSpawner | None) -> list[Gate]:
        if not spec.subagents:
            return []
        if spawner is None:
            raise InvalidSpec(
                "配置了 SubAgent 但未注入 SubAgentSpawner；"
                "assembly 注入 SubAgentService，单测注入实现该协议的假对象",
                subagents=[sub.name for sub in spec.subagents],
            )
        return [DelegateGate(_delegates(spec), spawner)]


def _delegates(spec: AgentSpec) -> list[Delegate]:
    return [Delegate(sub.name, sub.description, sub.session_mode) for sub in spec.subagents]


def _parts(caps: Capabilities) -> PromptParts:
    return PromptParts(
        skills=caps.skills,
        capabilities=caps.pool.prompt() if caps.pool is not None else "",
        loaded=caps.pool.loaded() if caps.pool is not None else "",
        instructions=caps.instructions,
        memory=caps.memory,
        knowledge=caps.knowledge,
        credentials=caps.credentials,
        workdir=caps.workdir,
        today=caps.today,
        language=caps.language,
        sandbox=caps.sandbox is not None,
    )


def _state(start: TurnStart) -> dict[str, Any]:
    chosen = {"approval_mode": start.approval_mode} if start.approval_mode else {}
    return {**chosen, **start.state}
