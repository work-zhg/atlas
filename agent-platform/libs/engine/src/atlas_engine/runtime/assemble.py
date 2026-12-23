"""spec + 能力对象 → agent 图。装配的唯一住所：装哪些中间件、什么顺序、系统提示词怎么拼，
都只在这里定（原生运行时，c4-model/agent/native-runtime/code-native-runtime-turn.html）。

原先分在三处：server 的 build.py 装一半中间件，kernel 的 create_deep_agent 再装技能、文件、
子智能体和提示词缓存，最后才交给 langchain 的 create_agent。现在合成一处，kernel 只提供
中间件本身。

★ 中间件的顺序带语义，按槽位交给 MiddlewareStack（kernel/stack.py 写着每个槽位为什么在那里）；
  这里只说「放进哪个槽位」，不排先后。提示词缓存不占槽位，永远在最内层：改系统提示词的
  中间件都在它外面，缓存前缀才不会每轮失效。
★ 不按模型做任何调整：系统提示词、工具、中间件只由 spec 和能力对象决定（原先的
  HarnessProfile 2026-10-19 删除）。也不装压缩：上下文管理只有调用方交来的那一套（槽位 ④）。
★ 本模块刻意保持纯净：不碰 DB、Redis、配置。测试用假模型 + 假能力对象即可脱离一切基础设施
  装配出真实的图 —— IO 的收集在 server 的 executor/assembly.py。
"""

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
    """自动模式的判断器从哪拿模型和用户的要求。

    setup 在第一次判断时才调（多数段落用不到判断器，不该为它多一次平台请求）：返回 None =
    没有配置判断器（按没有判断器处理）；配了但现在用不了就抛错（退回请示）。
    """

    setup: Callable[[], Awaitable[JudgeSetup | None]]
    timeout_s: float


@dataclass(frozen=True)
class Capabilities:
    """一段的能力：server 收集好交进来（IO 都在 server），engine 据此装配。

    一律可缺省 —— None / 空的含义是**该能力结构性不存在**（对应工具不注册），不是「注册后调用
    才报错」：后者模型看得见、每次尝试烧一轮 token。
    """

    #: 主模型（runtime.models.build_chat_model 造的，server 只当它是个不透明的对象）
    model: Any
    #: 看截图用的模型（inspect_screenshot）。None = 不装这个工具；server 在主模型能看图时交主模型
    vision_model: Any = None
    tools: Sequence[ToolSpec] = ()
    #: MCP 工具多时改成按需加载：模型平时只看到名字，用 tool_search 加载定义
    deferred_tools: Sequence[ToolSpec] = ()
    filesystem: FilesystemProtocol | None = None
    sandbox: SandboxProtocol | None = None
    skills: Sequence[SkillRef] = ()
    approvals: ApprovalGate | None = None
    judge: JudgePort | None = None
    spawner: SubAgentSpawner | None = None
    #: 上下文流水线的端口；None = 不装（测试）
    context: ContextPorts | None = None
    #: 持久指令（平台 → 用户 → 工作区）、记忆常驻块
    instructions: str | None = None
    memory: str | None = None
    #: 知识集目录「可查的知识」（知识集方案 §3.1 第一层）。None = 这一轮没有能查的知识集
    knowledge: str | None = None
    #: 沙箱里这一轮有哪些凭据、怎么用（server 渲染好，只有名字和用途、不含原文）。None = 没有
    credentials: str | None = None
    #: 提示词缓存的 TTL。None = 不打缓存标记（模型不支持，或智能体没开）
    prompt_cache_ttl: Literal["5m", "1h"] | None = None
    #: 工作区在沙箱里的路径：命令的 cwd，也是提示词里告诉模型的工作区
    workdir: str = DEFAULT_WORKDIR
    #: 今天的日期（server 按部署时区算好），写进系统提示词。None = 不写
    today: date | None = None
    #: 这个 run 之前几段已经计入 token 上限的量（max_total_tokens 跨段累计）
    prior_tokens: int = 0
    #: 工具结果的打码函数（如这一轮下发进沙箱的 SSH 私钥）。None = 不打码
    redact: Callable[[str], str] | None = None


class GraphBuilder:
    """spec + 能力 → 编译好的图。纯函数，不碰数据库、Redis 和配置。

    ★ 能力缺省就不注册对应的工具；配了却没注入（如配了子智能体却没有 spawner）直接报错。
    """

    @staticmethod
    def build(spec: AgentSpec, caps: Capabilities) -> Any:
        """原生运行时装配的入口：spec + 能力 → 图（交给 TurnDriver 驱动）。"""
        context = None
        if caps.context is not None:
            regenerable = TOOL_REGISTRY.read_only([*caps.tools, *caps.deferred_tools])
            context = context_pipeline(spec, caps.context, regenerable=regenerable)
        judge = AutoJudge(caps.judge.setup, timeout_s=caps.judge.timeout_s) if caps.judge else None
        return GraphBuilder.wire(spec, caps, context=context, judge=judge)

    @staticmethod
    def wire(spec: AgentSpec, caps: Capabilities, *, context: Any, judge: AutoJudge | None) -> Any:
        """上下文流水线、判断器已经造好时的装配（测试直接交自己造的那一份）。

        judge 是自动模式的判断器（None = 没有配置：判断格按没有判断器处理，见
        PermissionMiddleware）；server 实现的工具（MCP、知识库、记忆）在这里转成框架的工具，
        deferred_tools 只给名字，模型用 tool_search 按需加载定义（上下文管理 §13）。
        """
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
        """装哪些中间件、各放哪个槽位。"""
        # ★ 中间件顺序即语义：挂起 → 提问 → 审批 → 上下文 → 工具 → 限额 → 子智能体，
        #   提示词缓存永远在最内层（见模块文档）。
        stack = MiddlewareStack()
        # ★ 无条件装：它无状态、零开销（只扫最后几条消息），而「悬空的 tool_call
        #   续跑时自愈」这条判据对任何 agent 都有价值 —— 不只是配了子智能体或
        #   高风险工具的那些。图入口的补悬空调用也在它里面。
        stack.add(Slot.SUSPEND, SuspensionMiddleware())
        if ASK_USER_TOOL in spec.tool_names:
            # 任何模式都允许提问（doc/ask-user-question-design.html）
            stack.add(Slot.ASK, AskUserMiddleware(gate=caps.approvals))
        if spec.browser and caps.sandbox is not None:
            # 开了浏览器：遇到登录请人接管（c4-model/agent/browser/code-browser-takeover.html）。
            # 浏览器在沙箱里，没有沙箱就没有浏览器，也就不该看到这个工具
            stack.add(Slot.ASK, TakeoverMiddleware(gate=caps.approvals))
        # ★ 无条件装：问不问人由审批模式决定（doc/native-approval-mode-design.html），
        #   不再取决于作者有没有配必审工具。规划模式的 exit_plan_mode 也由它提供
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
        # 上下文流水线（外置、清理、压缩、提醒、失败恢复）。★ 大结果外置在它的 wrap_tool_call 上：
        #   槽位 ④ 包在工具（⑤）外面，execute、MCP 等所有工具的结果都经过它
        if context is not None:
            stack.add(Slot.CONTEXT, context)
        # 工具槽位里技能清单、文件工具在最前（同槽位按交进来的先后）
        if caps.skills:
            # 空列表不装：一个内容为空的技能段只会白占提示词
            stack.add(Slot.TOOLS, SkillsMiddleware(skills=list(caps.skills)))
        # 文件工具白名单：未勾 filesystem 是空表，不装文件中间件，模型看不到任何文件工具。
        # 没注入 filesystem = 没有存储 = 没有文件能力，白名单无从谈起。execute 不在此列，它归
        # SandboxMiddleware
        fs_tools = TOOL_REGISTRY.filesystem_tools(spec.tool_names)
        if caps.filesystem is not None and fs_tools:
            stack.add(Slot.TOOLS, FilesystemMiddleware(filesystem=caps.filesystem, tools=fs_tools))
        if caps.sandbox is not None:
            from atlas_engine.kernel.middleware.sandbox import SandboxMiddleware

            stack.add(Slot.TOOLS, SandboxMiddleware(sandbox=caps.sandbox))
        if caps.filesystem is not None and caps.vision_model is not None:
            # 看截图（inspect_screenshot）：通用工具，不看开没开浏览器 —— 截图在工作区里，单独问一次
            # 看图模型，图不进主上下文
            stack.add(
                Slot.TOOLS, ScreenMiddleware(filesystem=caps.filesystem, model=caps.vision_model)
            )
        # 延迟工具（上下文管理 §13）：MCP 工具多时只给名字，模型用 tool_search 按需加载定义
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
        """配了子智能体才有 task 工具。"""
        # ★ SubAgent 不设层数：native SubAgent 的 spec 带着同一份名录（spec_for_subagent），
        #   它的子 run 在这里同样装上 task。跑飞的递归由整棵树的累计上限兜住（SubAgentService）。
        if not spec.subagents:
            return None
        if spawner is None:
            # §13.2 不允许静默降级：配了 SubAgent 却没注入 spawner，砍掉 task
            # 会让模型按「没有帮手」的方式做事，而配置界面显示它有 —— 报错。
            raise InvalidSpec(
                "配置了 SubAgent 但未注入 SubAgentSpawner；"
                "assembly 注入 SubAgentService，单测注入实现该协议的假对象",
                subagents=[sub.name for sub in spec.subagents],
            )
        # 只交 name / description / session_mode 给 task 的工具描述 —— SubAgent 的模型、
        # 中间件、权限都在**子 run** 里按 spec_for_subagent 派生的 AgentSpec
        # 重新装配（detail/subagent.html §09）。task 不在图内跑子图：spawner 在 SubAgent
        # 自己的会话上起子 run，本段随即挂起；SubAgent 的图在这里完全不编译。
        return SubAgentMiddleware(
            subagents=[
                {
                    "name": sub.name,
                    "description": sub.description,
                    "system_prompt": sub.system_prompt,
                    # 工具描述按模式说明「记不记得 / 能不能同轮并行」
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
        """按槽位排好的中间件 + 模型 + 工具 → 编译好的图。只做机械的事，装什么在 wire 定。

        ★ 提示词缓存排在最内层：它给最终的请求打标记（系统提示词、最后一个工具、消息尾），
          在它外面改系统提示词的中间件才不会让缓存前缀每轮失效。装不装、TTL 多长由调用方定
          （模型支不支持、用户开没开只有 server 知道）。
        ★ 图状态就是 langchain 的 AgentState；不用 checkpointer —— 历史每轮从 message 表重建。
        """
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
