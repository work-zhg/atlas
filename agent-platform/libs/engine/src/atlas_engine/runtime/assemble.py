from __future__ import annotations

from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from datetime import date
from typing import TYPE_CHECKING, Any, Literal

from atlas_engine.contracts import DEFAULT_WORKDIR, InvalidSpec
from atlas_engine.contracts.tools import ToolSpec
from atlas_engine.kernel.middleware.ask_user import AskUserMiddleware
from atlas_engine.kernel.middleware.auto_judge import AutoJudge, JudgeSetup
from atlas_engine.kernel.middleware.filesystem import FilesystemMiddleware
from atlas_engine.kernel.middleware.limits import RunBudgetMiddleware, ToolGovernorMiddleware
from atlas_engine.kernel.middleware.malformed import MalformedCallMiddleware
from atlas_engine.kernel.middleware.permission import PermissionMiddleware
from atlas_engine.kernel.middleware.screen import ScreenMiddleware
from atlas_engine.kernel.middleware.skills import SkillsMiddleware
from atlas_engine.kernel.middleware.subagents import SubAgentMiddleware
from atlas_engine.kernel.middleware.suspension import SuspensionMiddleware
from atlas_engine.kernel.middleware.takeover import TakeoverMiddleware
from atlas_engine.kernel.stack import MiddlewareStack, Slot
from atlas_engine.runtime.context import ContextPorts, context_pipeline
from atlas_engine.runtime.prompt import PromptLayers
from atlas_engine.runtime.tool_registry import ASK_USER_TOOL, TOOL_REGISTRY
from atlas_engine.runtime.tools import to_langchain

if TYPE_CHECKING:
    from langchain_core.language_models import BaseChatModel

    from atlas_engine.contracts import (
        ApprovalGate,
        FilesystemProtocol,
        SandboxProtocol,
        SkillRef,
        SubAgentSpawner,
    )
    from atlas_engine.contracts.spec import AgentSpec

__all__ = ["Capabilities", "GraphBuilder", "JudgePort"]


@dataclass(frozen=True)
class JudgePort:
    setup: Callable[[], Awaitable[JudgeSetup | None]]
    timeout_s: float


@dataclass(frozen=True)
class Capabilities:
    model: Any
    vision_model: Any = None
    tools: Sequence[ToolSpec] = ()
    deferred_tools: Sequence[ToolSpec] = ()
    filesystem: FilesystemProtocol | None = None
    sandbox: SandboxProtocol | None = None
    skills: Sequence[SkillRef] = ()
    approvals: ApprovalGate | None = None
    judge: JudgePort | None = None
    spawner: SubAgentSpawner | None = None
    context: ContextPorts | None = None
    instructions: str | None = None
    memory: str | None = None
    knowledge: str | None = None
    credentials: str | None = None
    prompt_cache_ttl: Literal["5m", "1h"] | None = None
    workdir: str = DEFAULT_WORKDIR
    today: date | None = None
    language: str | None = None
    prior_tokens: int = 0
    redact: Callable[[str], str] | None = None


class GraphBuilder:
    @staticmethod
    def build(spec: AgentSpec, caps: Capabilities) -> Any:
        context = None
        if caps.context is not None:
            regenerable = TOOL_REGISTRY.read_only([*caps.tools, *caps.deferred_tools])
            context = context_pipeline(spec, caps.context, regenerable=regenerable)
        judge = AutoJudge(caps.judge.setup, timeout_s=caps.judge.timeout_s) if caps.judge else None
        return GraphBuilder.wire(spec, caps, context=context, judge=judge)

    @staticmethod
    def wire(spec: AgentSpec, caps: Capabilities, *, context: Any, judge: AutoJudge | None) -> Any:
        tools = [to_langchain(t) for t in caps.tools]
        deferred = [to_langchain(t) for t in caps.deferred_tools]
        prompt = PromptLayers(
            authored=spec.system_prompt or "",
            tool_hints=PromptLayers.hints_for(
                spec,
                sandbox=caps.sandbox is not None,
                workdir=caps.workdir,
                knowledge=caps.knowledge,
                credentials=caps.credentials,
            ),
            instructions=caps.instructions,
            memory_block=caps.memory,
            today=caps.today,
            language=caps.language,
        )
        return GraphBuilder.compile(
            caps.model,
            system_prompt=prompt.render(),
            tools=tools,
            stack=GraphBuilder._stack(
                spec, caps, tools=tools, deferred=deferred, context=context, judge=judge
            ),
            prompt_cache_ttl=caps.prompt_cache_ttl,
        )

    @staticmethod
    def _stack(
        spec: AgentSpec,
        caps: Capabilities,
        *,
        tools: list[Any],
        deferred: list[Any],
        context: Any,
        judge: AutoJudge | None,
    ) -> MiddlewareStack:
        stack = MiddlewareStack()
        stack.add(Slot.SUSPEND, SuspensionMiddleware())
        stack.add(Slot.SUSPEND, MalformedCallMiddleware())
        if ASK_USER_TOOL in spec.tool_names:
            stack.add(Slot.ASK, AskUserMiddleware(gate=caps.approvals))
        if spec.browser and caps.sandbox is not None:
            stack.add(Slot.ASK, TakeoverMiddleware(gate=caps.approvals))
        stack.add(
            Slot.PERMISSION,
            PermissionMiddleware(
                effects=TOOL_REGISTRY.effects([*tools, *deferred]),
                default_mode=spec.approval.default_mode,
                gate=caps.approvals,
                execution_modes=spec.approval.execution_modes(),
                irreversible=TOOL_REGISTRY.irreversible(),
                judge=judge,
            ),
        )
        if context is not None:
            stack.add(Slot.CONTEXT, context)
        if caps.skills:
            stack.add(Slot.TOOLS, SkillsMiddleware(skills=list(caps.skills)))
        fs_tools = TOOL_REGISTRY.filesystem_tools(spec.tool_names)
        if caps.filesystem is not None and fs_tools:
            stack.add(Slot.TOOLS, FilesystemMiddleware(filesystem=caps.filesystem, tools=fs_tools))
        if caps.sandbox is not None:
            from atlas_engine.kernel.middleware.sandbox import SandboxMiddleware

            stack.add(Slot.TOOLS, SandboxMiddleware(sandbox=caps.sandbox))
        if caps.filesystem is not None and caps.vision_model is not None:
            stack.add(
                Slot.TOOLS, ScreenMiddleware(filesystem=caps.filesystem, model=caps.vision_model)
            )
        if deferred:
            from atlas_engine.kernel.middleware.tool_search import ToolSearchMiddleware

            stack.add(Slot.TOOLS, ToolSearchMiddleware(deferred))
        stack.extend(Slot.TOOLS, TOOL_REGISTRY.middlewares(spec.tool_names))
        stack.add(
            Slot.LIMITS,
            RunBudgetMiddleware(
                max_steps=spec.limits.max_steps,
                max_tokens=spec.limits.max_total_tokens,
                prior_tokens=caps.prior_tokens,
            ),
        )
        stack.add(
            Slot.LIMITS,
            ToolGovernorMiddleware(concurrency=spec.limits.tool_concurrency, redact=caps.redact),
        )

        if (subagents := GraphBuilder._subagents(spec, caps.spawner)) is not None:
            stack.add(Slot.SUBAGENTS, subagents)
        return stack

    @staticmethod
    def _subagents(spec: AgentSpec, spawner: SubAgentSpawner | None) -> SubAgentMiddleware | None:
        if not spec.subagents:
            return None
        if spawner is None:
            raise InvalidSpec(
                "配置了 SubAgent 但未注入 SubAgentSpawner；"
                "assembly 注入 SubAgentService，单测注入实现该协议的假对象",
                subagents=[sub.name for sub in spec.subagents],
            )
        return SubAgentMiddleware(
            subagents=[
                {
                    "name": sub.name,
                    "description": sub.description,
                    "system_prompt": sub.system_prompt,
                    "session_mode": sub.session_mode,
                }
                for sub in spec.subagents
            ],
            spawner=spawner,
        )

    @staticmethod
    def compile(
        model: BaseChatModel,
        *,
        system_prompt: str = "",
        tools: Sequence[Any] = (),
        stack: MiddlewareStack | None = None,
        prompt_cache_ttl: Literal["5m", "1h"] | None = None,
    ) -> Any:
        from langchain.agents import create_agent
        from langchain_anthropic.middleware import AnthropicPromptCachingMiddleware

        middleware = (stack or MiddlewareStack()).ordered()
        if prompt_cache_ttl is not None:
            caching = AnthropicPromptCachingMiddleware(
                ttl=prompt_cache_ttl, unsupported_model_behavior="ignore"
            )
            middleware.append(caching)
        return create_agent(
            model,
            system_prompt=system_prompt,
            tools=list(tools) or None,
            middleware=middleware,
        ).with_config({"recursion_limit": 9_999})
