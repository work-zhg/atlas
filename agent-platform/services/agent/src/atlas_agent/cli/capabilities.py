from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from atlas_base import LOCALES, SOURCE_LOCALE, said
from atlas_engine.contracts.events import EventType
from atlas_engine.contracts.tool_names import (
    ASK_USER_QUESTION,
    CHART_TOOL,
    NOTIFY_ME,
    REQUEST_TAKEOVER,
)
from atlas_engine.contracts.tools import ToolSpec
from atlas_engine.runtime import (
    ASK_USER_DESCRIPTION,
    TAKEOVER_DESCRIPTION,
    AskUserQuestionInput,
    TakeoverAsk,
)
from atlas_engine.runtime.prompt import language_hint

from ..browser.plan import BrowserPlan, browser_hint
from ..charts import ChartTool
from ..credentials.delivery import CredentialDelivery, TurnCredentials
from ..credentials.repo import make_client
from ..domain.cli_adapters import CliModel, UnknownCli, cli_adapter
from ..errors import CapabilityUnavailable
from ..params import RuntimeConfig
from ..schedules.tools import ScheduleTools
from ..services.model_access import ModelResolver
from ..services.skill_seeder import SkillSeeder
from .tool_handoff import CliToolHandoff

if TYPE_CHECKING:
    from atlas_redis import RedisClient
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

    from ..executor.segment_data import Segment
    from ..settings import Settings

__all__ = ["CliCapabilities", "CliCapabilityAssembly"]

logger = logging.getLogger(__name__)


@dataclass
class CliCapabilities:
    mcp_servers: list[dict[str, Any]] = field(default_factory=list)
    system_prompt_append: str | None = None
    notices: list[tuple[EventType, dict[str, Any]]] = field(default_factory=list)
    model: CliModel | None = None
    credentials: TurnCredentials | None = None
    limits: dict[str, float] = field(default_factory=dict)
    permission_mode: str | None = None
    browser: BrowserPlan | None = None
    platform_tools: list[dict[str, Any]] = field(default_factory=list)
    called_here: dict[str, ToolSpec] = field(default_factory=dict)
    agent_name: str = ""
    locale: str = SOURCE_LOCALE


class CliCapabilityAssembly:
    def __init__(self, settings: Settings, sessionmaker: async_sessionmaker[AsyncSession]) -> None:
        self._settings = settings
        self._sessionmaker = sessionmaker
        self._handoff = CliToolHandoff(settings)
        self._delivery = (
            CredentialDelivery(sessionmaker, git=make_client(settings))
            if sessionmaker is not None
            else None
        )
        self._schedules = (
            ScheduleTools(sessionmaker, settings) if sessionmaker is not None else None
        )

    async def resolve(self, segment: Segment, redis: RedisClient) -> CliCapabilities:
        servers, notices, catalog = await self._handoff.mcp_servers(segment, redis)
        browser = await self._browser(segment)
        sections = [language_hint(LOCALES[segment.locale]), catalog]
        tools: list[dict[str, Any]] = []
        if browser is not None:
            vision = await ModelResolver(self._settings).sees_images(segment.spec.model.model)
            sections.append(browser_hint(browser, vision=vision))
            tools = [REQUEST_TAKEOVER_TOOL]
        if CHART_TOOL in segment.spec.tool_names and segment.spec.cli is not None:
            tools.append(ChartTool().platform_tool(files=not segment.spec.cli.on_device))
        called_here = await self._schedule_tools(segment)
        tools += [_wire(tool) for tool in called_here.values()]
        if NOTIFY_ME in called_here:
            tools.append(ASK_USER_TOOL)
        credentials = await self._credentials(segment)
        if credentials is not None:
            sections.append(credentials.hint(masked=False))
        prompt = "\n\n".join(x for x in sections if x) or None
        return CliCapabilities(
            mcp_servers=servers,
            system_prompt_append=prompt,
            platform_tools=tools,
            called_here=called_here,
            notices=notices,
            model=await self._model(segment),
            credentials=credentials,
            limits={
                "idleS": self._settings.cli_prompt_idle_timeout_s,
                "toolIdleS": self._settings.cli_tool_idle_timeout_s,
            },
            browser=browser,
            agent_name=segment.spec.name,
            locale=segment.locale,
        )

    async def _schedule_tools(self, segment: Segment) -> dict[str, ToolSpec]:
        if self._schedules is None:
            return {}
        return {tool.name: tool for tool in await self._schedules.for_segment(segment)}

    async def _browser(self, segment: Segment) -> BrowserPlan | None:
        spec = segment.spec
        if not spec.browser:
            return None
        config = await RuntimeConfig(self._settings, self._sessionmaker).browser_config()
        plan = BrowserPlan.of(spec, config)
        if plan is not None and plan.runtime != "device":
            vision = await ModelResolver(self._settings).sees_images(spec.model.model)
            skills = list(plan.skills((), vision=vision))
            if skills:
                await self._seed_skills(segment, skills)
        return plan

    async def _seed_skills(self, segment: Segment, skills: list[Any]) -> None:
        try:
            await SkillSeeder(self._settings).seed(segment.thread, skills)
        except Exception:
            logger.warning("会话 %s 拷浏览器技能失败", segment.thread.thread_uuid, exc_info=True)

    async def _credentials(self, segment: Segment) -> TurnCredentials | None:
        cli = segment.spec.cli
        if self._delivery is None or cli is None or cli.on_device:
            return None
        return await self._delivery.for_turn(segment.thread)

    async def _model(self, segment: Segment) -> CliModel | None:
        spec = segment.spec
        if spec.cli is None:
            return None
        if spec.cli.model_source == "local_login":
            return None
        try:
            cli_adapter(spec.cli.cli_type)
        except UnknownCli as exc:
            raise CapabilityUnavailable(said(exc)) from exc
        _, endpoint = await ModelResolver(self._settings).resolve(
            segment.thread.agent_uuid, spec.name, [spec.model.model]
        )
        return CliModel(
            base_url=endpoint.universal_url,
            key=endpoint.api_key,
            model=spec.model.model,
            small_model=spec.model.model,
            headers={},
            prompt_cache=spec.model.prompt_cache,
        )


REQUEST_TAKEOVER_TOOL: dict[str, Any] = {
    "name": REQUEST_TAKEOVER,
    "description": TAKEOVER_DESCRIPTION,
    "inputSchema": TakeoverAsk.model_json_schema(),
}


ASK_USER_TOOL: dict[str, Any] = {
    "name": ASK_USER_QUESTION,
    "description": ASK_USER_DESCRIPTION,
    "inputSchema": AskUserQuestionInput.model_json_schema(),
}


def _wire(tool: ToolSpec) -> dict[str, Any]:
    schema = tool.parameters
    return {
        "name": tool.name,
        "description": tool.description,
        "inputSchema": schema if isinstance(schema, dict) else schema.model_json_schema(),
    }
