"""图表组件（c4-model/agent/chart/design-chart.html）：智能体的内置工具「图表」。

模型（render_chart）交一张「出图单」——图表类型、数据（直接给若干行，或会话工作区里一个
CSV / JSON 的路径）、哪一列画在哪（字段名沿用 ant-design-charts：xField、yField、colorField、
angleField），以及少量显示选项；平台检查、取数、补默认值，定格成一份完整的 ant-design-charts
配置交给界面，给模型只回一句话。

    tool      工具交付：原生拿 ToolSpec，CLI 拿 bridge 本机 MCP 上的平台工具；调用都落到出图
    render    出图：按顺序检查 → 取数 → 核字段 → 补默认值 → 定格（≤ 256 KB）→ 回执
    catalog   目录：第一期 10 种图的白名单、必填字段、默认值；工具说明和参数定义也从它生成
    data      取数：直接给的行，或工作区里的 CSV / JSON

依赖只往一个方向：tool → render → catalog、data → 工作区组件。组件不落库：图表随这次调用的
tool.completed 事件保存（artifact.chart），刷新、分享都从事件来。
"""

from __future__ import annotations

from .catalog import CATALOG_VERSION, ChartCatalog
from .render import ChartRejected, ChartRendered, ChartService, ChartSnapshot
from .tool import ChartArtifact, ChartContext, ChartTool, PlatformToolResult, RenderChartArgs

__all__ = [
    "CATALOG_VERSION",
    "ChartArtifact",
    "ChartCatalog",
    "ChartContext",
    "ChartRejected",
    "ChartRendered",
    "ChartService",
    "ChartSnapshot",
    "ChartTool",
    "PlatformToolResult",
    "RenderChartArgs",
]
