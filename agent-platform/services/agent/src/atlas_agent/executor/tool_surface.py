"""原生运行时 · 工具面（c4-model/agent/native-runtime/code-native-runtime-tools.html）。

这一段模型能调用哪些工具：MCP（多时改为延迟加载）、知识库检索、记忆工具、图表、Shell 沙箱，加上
技能清单和会话文件。内置工具的知识在 domain/tool_registry.py；这里只为一段装上它们需要的东西。

★ 凭据（c4-model/agent/credentials/design-credentials.html）每段取一次：交给 Shell 沙箱（第一次
  执行命令前写 HOME、命令环境，整份覆盖 Credential Vault），打码函数交给 ToolGovernor（每个工具结果
  都过一遍），凭据说明（名字和用途）进系统提示词。没勾 Shell、评测档不取：凭据进不了这一轮用的沙箱。
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any
from uuid import UUID

import redis.asyncio as aioredis
from atlas_engine.contracts.events import EventType
from atlas_engine.contracts.tool_names import CHART_TOOL
from atlas_engine.contracts.tools import ToolSpec
from atlas_engine.runtime.tool_registry import BASH_TOOL, FILESYSTEM_TOOL, reminders_for
from atlas_engine.runtime.tools import estimate_tokens

from atlas_agent.credentials.delivery import CredentialDelivery, TurnCredentials
from atlas_agent.errors import CapabilityUnavailable
from atlas_agent.executor.segment_data import Segment
from atlas_agent.providers.knowledge import make_knowledge_tools, require_client
from atlas_agent.sandbox.component import SandboxComponent
from atlas_agent.sandbox.exec import PollingPolicy, ShellSandbox
from atlas_agent.sandbox.native import WorkspaceRef, credential_proxy

from ..browser.host import session_env
from ..charts import ChartContext, ChartTool
from ..config import Settings
from ..outbound import current_identity
from ..providers.filesystem.skill_copy import (
    resolve_skills,
    seed_session_skills,
    skill_dir,
    skill_refs_for,
)
from ..providers.mcp import (
    MCP_PREFIX,
    CallContext,
    GatewayUnavailable,
    KeyAuth,
    McpSessions,
    NativeMcpTools,
    make_mcp_catalog,
    mcp_agent_access,
)
from ..providers.mcp.gateway import forget_access, servers_in
from ..skills import skill_directory
from ..stream.relay import EventRelay, RedisCancelToken

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

    from ..memory import MemoryTurn

logger = logging.getLogger(__name__)


class SandboxNotEnabled(CapabilityUnavailable):
    """勾了 Shell 但部署没开沙箱 —— 明确报错（§13.2），不静默少装 execute。"""


@dataclass
class ToolContribution:
    """工具面为一段交出的东西。"""

    #: 直接可见的外部工具（MCP、知识库、记忆、图表）
    extra_tools: list[ToolSpec] = field(default_factory=list)
    #: MCP 工具多时改为延迟工具：模型平时只看到名字，用 tool_search 按需加载
    deferred_tools: list[ToolSpec] = field(default_factory=list)
    #: execute 背后的沙箱。None = 没勾 Shell
    sandbox: Any = None
    #: 技能清单（已拷进会话的技能，只渲染、不扫描）
    skills: list[Any] = field(default_factory=list)
    #: 勾选的工具给出的提醒来源（待办），交给上下文管理追加
    reminders: list[Any] = field(default_factory=list)
    #: 模型能用 read_file 读回来的存储（勾了文件工具时就是工作区）。大结果外置写进这里；
    #: None = 读不回来，外置只能截断
    readable_store: Any = None
    #: 工具结果的打码函数（这一轮下发进沙箱的凭据原文）；None = 不打码
    redact: Callable[[str], str] | None = None
    #: 沙箱里有哪些凭据、怎么用（进系统提示词）；None = 没有
    credentials_hint: str | None = None


class ToolSurface:
    def __init__(
        self, settings: Settings, sessions: async_sessionmaker[AsyncSession] | None = None
    ) -> None:
        """sessions：取凭据用；None = 不下发（单测）。"""
        self._settings = settings
        self._credentials = CredentialDelivery(sessions) if sessions is not None else None
        self._charts = ChartTool()

    async def contribute(
        self,
        segment: Segment,
        *,
        run_id: UUID,
        redis: aioredis.Redis,
        sandbox: SandboxComponent | None,
        workspace: Any,
        memory: MemoryTurn | None,
        notices: list[tuple[EventType, dict[str, Any]]] | None = None,
        closers: list[Callable[[], Awaitable[None]]] | None = None,
    ) -> ToolContribution:
        """装上这一段的工具。MCP 解析失败冒泡成 run.failed，而不是少装几个工具就默默跑（§13.2）。"""
        # MCP 工具在这里解析成 ToolSpec —— engine 不认识 MCP 的传输与凭据
        # （§14）。工具定义读目录缓存，命中时装配不连网（MCP 详设 §05）。
        extra_tools = await self._mcp_tool_list(
            segment, run_id=run_id, redis=redis, notices=notices, closers=closers
        )
        # MCP 工具多时改为按需加载：定义不常驻上下文，模型用 tool_search 加载（上下文管理 §13）
        deferred = _deferred_mcp_tools(extra_tools, self._settings)

        # ★ 网页搜索不再是内置工具：它是 MCP 网关上的 serpapi 服务
        #   （mcp:serpapi:google_search），上游 key 只在网关里，走上面那条路。

        # 记忆工具：load_memory 随记忆挂上；勾了「记忆」的主会话再挂 save_memory / forget_memory
        if memory is not None:
            extra_tools = [*extra_tools, *memory.tools()]

        # 知识集（doc/design/knowledge-set-design.html §3.2 第二层）：knowledge_list /
        # knowledge_search。集合和库闭包捕获，参数里只有名称。★ 不进按需加载：目录（第一层）
        # 里提到它们，模型得一开始就看得到定义
        if segment.knowledge is not None:
            extra_tools = [
                *extra_tools,
                *make_knowledge_tools(
                    require_client(self._settings),
                    segment.knowledge,
                    source_ref=f"thread:{segment.thread_id}/run:{run_id}",
                ),
            ]

        # 图表（c4-model/agent/chart/design-chart.html）：数据文件经工作区读，和文件工具
        #   同一道路径关卡。没配对象存储时 workspace 为 None，只能直接给数据（说明里也不提文件）
        if CHART_TOOL in segment.spec.tool_names:
            ctx = ChartContext(thread_id=segment.thread_id, run_id=run_id, files=workspace)
            extra_tools = [*extra_tools, self._charts.for_segment(ctx)]

        # Shell 沙箱（doc/sandbox-opensandbox-design.html）。★ 这里只构造客户端，不建沙箱 ——
        #   沙箱在第一次 execute 时才按需创建（多数原生会话用不到）。
        #   按会话树的根绑定：子智能体与父会话共用一个；命令的 cwd 是会话的工作目录。
        shell = None
        secrets: TurnCredentials | None = None
        hint: str | None = None
        if BASH_TOOL in segment.spec.tool_names:
            if sandbox is None:
                raise SandboxNotEnabled(
                    "勾选了 Shell（bash）但服务端未开启沙箱（SANDBOX_ENABLED=false）"
                )
            settings = self._settings
            # 评测档跑的是评测题，不是用户的活：不放
            if self._credentials is not None and segment.spec.sandbox.profile != "bench":
                secrets = await self._credentials.for_turn(segment.thread)
            proxy = credential_proxy(segment.spec.sandbox)
            if secrets is not None:
                hint = secrets.hint(egress=proxy, masked=True)
            shell = ShellSandbox(
                native=sandbox.native,
                exec=sandbox.exec,
                ledger=sandbox.ledger,
                ws=WorkspaceRef.of_thread(segment.thread),
                run_id=run_id,
                spec=segment.spec.sandbox,
                # 带浏览器的沙箱：每条命令带上会话名，browser 命令按它各开各的标签页
                env=session_env(segment.thread) if segment.spec.sandbox.browser else None,
                # 被取消时分辨「用户要停」（中断命令）和交接、租约丢失（命令留着，接手的实例接上）
                cancel=RedisCancelToken(EventRelay(redis), run_id),
                polling=PollingPolicy(settings.sandbox_poll_min_s, settings.sandbox_poll_max_s),
                output_limit=settings.sandbox_output_limit_bytes,
                idle_s=settings.cli_tool_idle_timeout_s,
                stall_cpu_pct=settings.sandbox_stall_cpu_pct,
                credentials=secrets,
                # 开了凭据代理的沙箱才写 Credential Vault（带浏览器的没开）
                egress=sandbox.egress if proxy else None,
            )

        # 技能清单：描述取自技能应用；已下架的跳过并告诉用户（技能 / MCP 设计 §7.3）
        skill_metas, skipped = await resolve_skills(
            segment.spec.skills, skill_directory(self._settings)
        )
        # 逐个：下架的技能一般没有或就一两个；沙箱里删目录没有批量接口
        for item in skipped:
            if notices is not None:
                notices.append((EventType.SKILL_SKIPPED, item))
            if workspace is not None:
                # ★ 删掉技能目录里的这一版：只从索引里拿掉的话，模型仍可能凭记忆去读。
                #   技能目录一个人共用，下架的版本对他所有会话都该消失
                await workspace.adelete(skill_dir(item["slug"], item["version"]), recursive=True)

        # ★ 技能在会话创建时已经拷过；这里再确认一次（只是一次 HEAD）：老会话、改了智能体的技能
        #   配置都靠这一次补上。清单直接来自配置 —— 不扫描目录
        skills = (
            await seed_session_skills(workspace, skill_metas)
            if workspace is not None
            else skill_refs_for(skill_metas)
        )
        return ToolContribution(
            extra_tools=extra_tools,
            deferred_tools=deferred,
            sandbox=shell,
            skills=skills,
            reminders=reminders_for(set(segment.spec.tool_names)),
            readable_store=workspace if FILESYSTEM_TOOL in segment.spec.tool_names else None,
            redact=secrets.redactor() if secrets is not None else None,
            credentials_hint=hint,
        )

    async def _mcp_tool_list(
        self,
        segment: Segment,
        *,
        run_id: UUID,
        redis: aioredis.Redis,
        notices: list[tuple[EventType, dict[str, Any]]] | None,
        closers: list[Callable[[], Awaitable[None]]] | None = None,
    ) -> list[Any]:
        """spec 里的 mcp:* → BaseTool。漂移 / 没授权 / Key 停用 / 工具停用的经 notices 告知用户。

        经 MCP 网关：问网关「这个智能体的 Key 能用哪些服务和工具、Key 是什么」（一次），
        用不了的跳过并提示；工具定义读缓存的元数据，装配不连 MCP 服务。
        同一个 Run 段对同一个服务复用一个会话，段结束时经 closers 关掉。
        ★ 子智能体的会话记在父智能体名下：用同一把 Key。
        """
        if not any(name.startswith(MCP_PREFIX) for name in segment.spec.tool_names):
            return []  # 不碰注册表：没用 MCP 的 agent 不该因为 MCP 网关不可用而失败
        s = self._settings
        ident = current_identity()
        ctx = CallContext(
            run_id=run_id,
            thread_id=segment.thread_id,
            user_id=segment.thread.created_by_uuid,
            # 执行器在 run 开始时设好的出站身份（以 Agent 为权限时是数字员工）
            auth_uid=ident.auth_uid if ident else None,
        )
        catalog = await make_mcp_catalog(s, redis)
        agent_id = segment.thread.agent_uuid
        try:
            access = await mcp_agent_access(
                s, agent_id, name=segment.spec.name, owner=segment.thread.created_by_uuid
            )
        except GatewayUnavailable as exc:
            # 网关不可用 = 这些服务此刻用不了：跳过并提示，对话照常（§6.7 ③）
            for server in sorted(servers_in(segment.spec.tool_names)):
                if notices is not None:
                    notices.append(
                        (
                            EventType.MCP_TOOL_SKIPPED,
                            {
                                "server": server,
                                "tools": [],
                                "reason": "unavailable",
                                "subject": str(agent_id),
                                "message": f"{exc}，本轮不装这个服务的工具",
                            },
                        )
                    )
            return []
        sessions = McpSessions(
            auth=KeyAuth(access.key) if access.key else None,
            fetch_key=self._key_fetcher(segment),
        )
        if closers is not None:
            closers.append(sessions.aclose)
        tools = NativeMcpTools(
            catalog,
            call_timeout_s=s.mcp_call_timeout_s,
            max_result_chars=s.mcp_max_result_chars,
        )
        return await tools.tools_for(
            segment.spec.tool_names,
            ctx,
            digests=segment.spec.mcp_tool_digests,
            drift_policy=segment.spec.mcp_drift_policy,
            reviews=catalog.reviews(),
            notices=notices,
            access=access,
            sessions=sessions,
        )

    def _key_fetcher(self, segment: Segment) -> Callable[[], Awaitable[str | None]]:
        """Key 被网关拒绝时重新取一次（可能刚被重置）。取不到（网关也不可用）当作没有新 Key。"""
        agent_id = segment.thread.agent_uuid

        async def fetch() -> str | None:
            forget_access(agent_id)
            try:
                access = await mcp_agent_access(
                    self._settings,
                    agent_id,
                    name=segment.spec.name,
                    owner=segment.thread.created_by_uuid,
                )
            except GatewayUnavailable:
                return None
            return access.key

        return fetch


def _deferred_mcp_tools(tools: list[ToolSpec], settings: Settings) -> list[ToolSpec]:
    """MCP 工具数量或定义总量超过阈值 → 全部改为延迟工具；否则照常常驻。"""
    if not tools:
        return []
    size = sum(estimate_tokens(t) for t in tools)
    if len(tools) > settings.deferred_tools_min_count or size > settings.deferred_tools_min_tokens:
        return list(tools)
    return []
