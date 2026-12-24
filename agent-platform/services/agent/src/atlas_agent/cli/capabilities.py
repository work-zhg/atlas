"""本轮交给 CLI 的能力（code-cli-runtime-turn.html · CliCapabilityAssembly）。

MCP 服务的连接配置（经 MCP 网关）、模型接入（平台的模型网关地址和智能体的客户端 Key）、这一轮的
凭据（凭据组件按以谁的身份运行每轮取一次：私密文件、环境变量由会话 Pod 起 bridge 前写进 Pod，令牌
整份覆盖 Credential Vault，打码规则交内容翻译；本机 CLI 不取）、时限。
任何一项不可用就在开始前报 run.failed，并说明是哪一项 —— CLI 跑起来也会在中途失败，而且错误
藏在 CLI 的输出里。

★ MCP 和模型在建会话（session.open）时一次性下发，整个会话沿用：CLI 进程启动时读取这些配置，
  中途换不了。
★ 知识库也是 MCP 网关上的服务（平台服务）：CLI 不直连知识库。每个网关服务的配置都带上这次会话的
  身份凭据（providers/mcp/grant.py），网关验签后给上游写这一轮的 auth-uid。
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from atlas_engine.contracts.events import EventType
from atlas_engine.contracts.tool_names import CHART_TOOL, REQUEST_TAKEOVER
from atlas_engine.runtime import TAKEOVER_DESCRIPTION, TakeoverAsk

from ..browser.plan import BrowserPlan, browser_hint
from ..charts import ChartTool
from ..credentials.delivery import CredentialDelivery, TurnCredentials
from ..domain.cli_adapters import CliModel, UnknownCli, cli_adapter
from ..errors import CapabilityUnavailable
from ..runtime_config import RuntimeConfig
from ..services.model_access import ModelResolver
from ..services.skill_seeder import SkillSeeder
from .tool_handoff import CliToolHandoff

if TYPE_CHECKING:
    from atlas_redis import RedisClient
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

    from ..config import Settings
    from ..executor.segment_data import Segment

__all__ = ["CliCapabilities", "CliCapabilityAssembly"]

logger = logging.getLogger(__name__)


@dataclass
class CliCapabilities:
    """本轮交给 CLI 的全部能力。"""

    #: MCP 服务的连接配置（网关上的服务 + 知识库 MCP）
    mcp_servers: list[dict[str, Any]] = field(default_factory=list)
    #: 追加在 CLI 系统提示词后面的：知识集目录（知识集方案 §3.4）、浏览器的操作方式、凭据说明。
    #: None = 都没有。★ 只在开会话时交给 CLI：会话中途改了凭据，下次开会话才换
    system_prompt_append: str | None = None
    #: 解析时要告诉用户的（比如 MCP 网关不可用，这些服务本会话不下发）
    notices: list[tuple[EventType, dict[str, Any]]] = field(default_factory=list)
    #: 平台的模型接入；None = 本机 CLI 用电脑上自己的登录
    model: CliModel | None = None
    #: 这一轮的凭据（c4-model/agent/credentials/design-credentials.html）：home、env 由会话 Pod
    #: 起 bridge 前写进 Pod，egress 整份覆盖 Credential Vault，mask 给工具输出打码。None = 不下发
    #: （本机 CLI 用电脑自己的凭据）
    credentials: TurnCredentials | None = None
    #: 一轮的时限：只下发静默检测的两个阈值（唯一的「卡死」判据）。截止、审批等待、
    #: 重连窗口不下发 = 不限：CLI 在干活就不中断，审批只由人决定
    limits: dict[str, float] = field(default_factory=dict)
    #: 这一轮按什么权限模式要求 CLI（平台取值，ModeMapping.platform_mode）。本机 CLI 开会话时交给
    #: 电脑上的连接器，按本机策略的上限核对；None = 没定
    permission_mode: str | None = None
    #: 浏览器（c4-model/agent/browser/design-browser.html）：开了就换浏览器 CLI 镜像；None = 没开
    browser: BrowserPlan | None = None
    #: 平台工具（atlas_host.PlatformTool 的线上形态）：bridge 起本机 MCP 提供给 CLI，调用经
    #: tool.call 回到平台。开了浏览器才有 request_takeover，勾了图表才有 render_chart
    platform_tools: list[dict[str, Any]] = field(default_factory=list)


class CliCapabilityAssembly:
    def __init__(self, settings: Settings, sessionmaker: async_sessionmaker[AsyncSession]) -> None:
        self._settings = settings
        self._sessionmaker = sessionmaker
        self._handoff = CliToolHandoff(settings)
        #: 没有库（单测）= 不下发凭据
        self._delivery = CredentialDelivery(sessionmaker) if sessionmaker is not None else None

    async def resolve(self, segment: Segment, redis: RedisClient) -> CliCapabilities:
        """解析本轮的能力。不可用抛 CapabilityUnavailable（调用方报 run.failed）。"""
        servers, notices, catalog = await self._handoff.mcp_servers(segment, redis)
        browser = await self._browser(segment)
        sections = [catalog]
        tools: list[dict[str, Any]] = []
        if browser is not None:
            # 浏览器：告诉 CLI 这次能用哪几种操作方式；请人接管是平台工具（不设期限）
            vision = await ModelResolver(self._settings).sees_images(segment.spec.model.model)
            sections.append(browser_hint(browser, vision=vision))
            tools = [REQUEST_TAKEOVER_TOOL]
        if CHART_TOOL in segment.spec.tool_names and segment.spec.cli is not None:
            # 图表（c4-model/agent/chart/design-chart.html）：本机 CLI 的文件平台读不到，
            # 说明里不提数据文件
            tools.append(ChartTool().platform_tool(files=not segment.spec.cli.on_device))
        credentials = await self._credentials(segment)
        if credentials is not None:
            # 凭据说明：不说的话 CLI 会自己去翻找凭据，自动模式把这当成找凭据拦下。会话 Pod 带浏览器
            # 时不开凭据代理（PodRequest.credential_proxy）；CLI 看到的是原始输出，不说打码
            sections.append(credentials.hint(egress=browser is None, masked=False))
        prompt = "\n\n".join(x for x in sections if x) or None
        return CliCapabilities(
            mcp_servers=servers,
            system_prompt_append=prompt,
            platform_tools=tools,
            notices=notices,
            model=await self._model(segment),
            credentials=credentials,
            limits={
                "idleS": self._settings.cli_prompt_idle_timeout_s,
                "toolIdleS": self._settings.cli_tool_idle_timeout_s,
            },
            browser=browser,
        )

    async def _browser(self, segment: Segment) -> BrowserPlan | None:
        """开了浏览器：换算浏览器配置（每轮读运行期配置），把浏览器技能拷进这个会话。

        部署没有浏览器 CLI 镜像时抛 BrowserNotConfigured：本轮不开始，告诉用户。
        """
        spec = segment.spec
        if not spec.browser:
            return None
        config = await RuntimeConfig(self._settings, self._sessionmaker).browser_config()
        plan = BrowserPlan.of(spec, config)
        if plan is not None and plan.runtime != "device":
            # 本机 CLI 的技能随浏览器组件装在电脑上；会话 Pod 里的拷进会话
            vision = await ModelResolver(self._settings).sees_images(spec.model.model)
            skills = list(plan.skills((), vision=vision))
            if skills:
                await self._seed_skills(segment, skills)
        return plan

    async def _seed_skills(self, segment: Segment, skills: list[Any]) -> None:
        """浏览器技能不在智能体配的技能里（随开关自动带上）：建会话时没拷，每轮确认一次。

        只是 HEAD：拷过的不再拷。
        """
        try:
            await SkillSeeder(self._settings).seed(segment.thread, skills)
        except Exception:
            # 技能拷不进去不挡住这一轮：浏览器照样能用，模型少一份说明
            logger.warning("会话 %s 拷浏览器技能失败", segment.thread.thread_uuid, exc_info=True)

    async def _credentials(self, segment: Segment) -> TurnCredentials | None:
        """凭据每轮取一次（停用、删除下一轮生效）。本机 CLI 不取：它在用户自己的电脑上。"""
        cli = segment.spec.cli
        if self._delivery is None or cli is None or cli.on_device:
            return None
        return await self._delivery.for_turn(segment.thread)

    async def _model(self, segment: Segment) -> CliModel | None:
        """Pod 里 CLI 的模型接入（模型管理方案设计 8.1）。

        不认识的 CLI 类型、Key 待分配、停用或模型没分配：抛出来，本轮不开始。

        下发模型网关地址 + 智能体的客户端 Key + 模型名；Pod 里不再有供应商凭据。
        ★ CLI 的轻量模型也指向同一个模型：不指的话 CLI 会去找一个它默认的、Key 里未必有的模型。
        ★ 提示词缓存与原生同一条规则（executor/assembly.py 的 _prompt_cache_ttl）：智能体开了
          就让 CLI 发 cache_control。
        """
        spec = segment.spec
        if spec.cli is None:
            return None
        if spec.cli.model_source == "local_login":
            return None  # 本机 CLI 用电脑上自己的登录：不取 Key、不查模型分配
        try:
            cli_adapter(spec.cli.cli_type)
        except UnknownCli as exc:  # 保存时会拦；以前存进去的在这里说清楚
            raise CapabilityUnavailable(str(exc)) from exc
        _, endpoint = await ModelResolver(self._settings).resolve(
            segment.thread.agent_uuid, spec.name, [spec.model.model]
        )
        return CliModel(
            base_url=endpoint.base_url,
            key=endpoint.api_key,
            model=spec.model.model,
            small_model=spec.model.model,
            headers={},
            prompt_cache=spec.model.prompt_cache,
        )


#: 请人接管浏览器（平台工具）：描述和参数和原生的 request_takeover 是同一份
REQUEST_TAKEOVER_TOOL: dict[str, Any] = {
    "name": REQUEST_TAKEOVER,
    "description": TAKEOVER_DESCRIPTION,
    "inputSchema": TakeoverAsk.model_json_schema(),
}
