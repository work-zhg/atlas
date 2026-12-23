"""图表 · 工具交付（c4-model/agent/chart/code-chart-tool.html）。

模型怎么调到图表工具、结果怎么回去。智能体勾了「图表」（工具目录里的 chart，模型侧名
render_chart）时，两种运行时各从这里拿一份：

    原生    工具面每段装配时拿 ToolSpec（for_segment）；结果是 ToolResult：content = 回执，
            artifact = {chart: 快照}（只进事件、不进模型上下文，记忆的「已记住 #131」也这么
            显示）
    CLI     开会话时拿平台工具定义（platform_tool），由 bridge 在本机 MCP 上提供给 CLI
            （mcp__atlas__render_chart，和 request_takeover 同一条通道）；CLI 调用时 bridge 发
            tool.call 回到 server，CLI 运行时交给 call_online。界面结果不回给 CLI（256 KB 的配置
            可能进它的上下文），由 CLI 运行时按调用 id 补到这次调用的 tool.completed 上

两份的说明和参数定义相同，都由目录生成；调用都落到同一个出图服务。

★ 会话、工作区由 ChartContext 带，不进参数：一旦模型能指定，就能让平台去读别的会话的文件。
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Literal
from uuid import UUID

from atlas_engine.contracts.tool_names import RENDER_CHART
from atlas_engine.contracts.tools import ToolResult, ToolSpec

from .catalog import FIELD_KEYS, ChartCatalog
from .data import WorkspaceReader
from .render import ChartRejected, ChartRendered, ChartRequest, ChartService, ChartSnapshot

__all__ = ["ChartArtifact", "ChartContext", "ChartTool", "PlatformToolResult", "RenderChartArgs"]

logger = logging.getLogger(__name__)

#: 参数里认识的项；写在顶层的别的项并进 options，一起过白名单（模型常把整份配置平铺着写）
_ARGS = frozenset({"type", "title", "data", "data_file", "children", "options", *FIELD_KEYS})


@dataclass(frozen=True)
class ChartContext:
    """这次调用的环境。由运行时组装时给出，模型改不了。"""

    thread_id: UUID
    run_id: UUID
    #: 会话工作区；None = 读不到文件（本机 CLI 的文件在使用者电脑上；部署没配对象存储），
    #: 只能直接给数据
    files: WorkspaceReader | None
    runtime: Literal["native", "cli"] = "native"


@dataclass(frozen=True)
class PlatformToolResult:
    """CLI 一次平台工具调用的结果：回给 CLI 的文字和是否出错，加上留在平台的界面结果。"""

    text: str
    is_error: bool
    #: 界面结果（{chart: 快照}）：不回 CLI，由 CLI 运行时按调用 id 补进 tool.completed
    artifact: dict[str, Any] | None = None

    def wire(self) -> dict[str, Any]:
        """回给 bridge 的 ToolCallResult 线上形态。"""
        return {"content": self.text, "isError": self.is_error}


class ChartArtifact:
    """给界面的那份。"""

    @staticmethod
    def of(snapshot: ChartSnapshot) -> dict[str, Any]:
        """原生、CLI 的形状逐字段一致。"""
        return {"chart": snapshot.to_json()}


def _given(value: Any) -> bool:
    return value is not None and value != ""


class RenderChartArgs:
    """工具参数（JSON Schema 由目录生成）。"""

    @staticmethod
    def parse(arguments: Mapping[str, Any]) -> ChartRequest:
        """→ 出图单。不核对：形状不对由出图按顺序检查、说明。"""
        extras = {str(k): v for k, v in arguments.items() if k not in _ARGS}
        options: Any = arguments.get("options")
        if options is None:
            options = {}
        if extras and isinstance(options, Mapping):
            options = {**extras, **options}
        return ChartRequest(
            kind=arguments.get("type"),
            title=arguments.get("title"),
            data=arguments.get("data"),
            data_file=arguments.get("data_file") if _given(arguments.get("data_file")) else None,
            fields={k: arguments[k] for k in FIELD_KEYS if _given(arguments.get(k))},
            children=arguments.get("children"),
            options=options,
        )


class ChartTool:
    """两种运行时的入口。没有状态：进程里构造一个，各段共用。"""

    def __init__(self, service: ChartService | None = None) -> None:
        self._service = service or ChartService()

    @property
    def catalog(self) -> ChartCatalog:
        return self._service.catalog

    def for_segment(self, ctx: ChartContext) -> ToolSpec:
        """原生：一段的图表工具。call 闭包捕获这次的 ChartContext。"""
        files = ctx.files is not None

        async def call(**arguments: Any) -> ToolResult:
            outcome = await self._render(arguments, ctx)
            if isinstance(outcome, ChartRendered):
                return ToolResult(
                    content=outcome.receipt, artifact=ChartArtifact.of(outcome.snapshot)
                )
            return ToolResult(content=outcome.receipt, is_error=True)

        return ToolSpec(
            name=RENDER_CHART,
            description=self.catalog.describe(files=files),
            parameters=self.catalog.parameters(files=files),
            call=call,
        )

    def platform_tool(self, *, files: bool) -> dict[str, Any]:
        """CLI：平台工具定义（atlas_host.PlatformTool 的线上形态），和原生同一份说明和参数。

        files=False：本机 CLI，平台读不到它的文件，说明里不提数据文件。
        """
        return {
            "name": RENDER_CHART,
            "description": self.catalog.describe(files=files),
            "inputSchema": self.catalog.parameters(files=files),
        }

    async def call_online(self, params: Mapping[str, Any], ctx: ChartContext) -> PlatformToolResult:
        """CLI 的 tool.call：出图，文字回 CLI，界面结果留给 CLI 运行时。"""
        arguments = params.get("arguments")
        if not isinstance(arguments, Mapping):
            return PlatformToolResult("参数要是对象，请按工具说明重新调用。", is_error=True)
        outcome = await self._render(arguments, ctx)
        if isinstance(outcome, ChartRendered):
            return PlatformToolResult(
                outcome.receipt, is_error=False, artifact=ChartArtifact.of(outcome.snapshot)
            )
        return PlatformToolResult(outcome.receipt, is_error=True)

    async def _render(
        self, arguments: Mapping[str, Any], ctx: ChartContext
    ) -> ChartRendered | ChartRejected:
        outcome = await self._service.render(RenderChartArgs.parse(arguments), ctx.files)
        if isinstance(outcome, ChartRendered):
            snap = outcome.snapshot
            logger.info(
                "run %s 画了一张图：%s，%d 行，%d 字节（%s）",
                ctx.run_id,
                snap.kind,
                snap.rows,
                snap.bytes,
                ctx.runtime,
            )
        else:
            logger.info(
                "run %s 的图被退回：%s（%s）",
                ctx.run_id,
                "、".join(f"{i.category}:{i.path}" for i in outcome.issues),
                ctx.runtime,
            )
        return outcome
