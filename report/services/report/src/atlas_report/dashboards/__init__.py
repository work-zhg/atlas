"""看板领域：一组图表（一张图只属于一个看板）、排版样式、筛选器，草稿和发布；把看板筛选绑定到每张图；
导出数据；回答「哪些图用到了某个字段、指标」。

依赖取数（结构化查询是取数领域的值对象；导出逐张图取数）、数据集（筛选按字段编码自动关联）、身份与权限。
"""

from .binding import (
    DAY_PRESETS,
    MINUTE_PRESETS,
    MONTH_PRESETS,
    Binding,
    FilterBinding,
    SkippedFilter,
    time_range,
)
from .docs import ChartDoc, DashboardDoc, FilterDoc
from .export import DataExport
from .model import CHART_TYPES, BoardFilter, Chart, Dashboard, DashboardStar, FilterKind, Status
from .service import (
    Bound,
    ChartUsage,
    DashboardFilter,
    DashboardRow,
    DashboardService,
    DashboardSummary,
    DashboardView,
)

__all__ = [
    "CHART_TYPES",
    "DAY_PRESETS",
    "MINUTE_PRESETS",
    "MONTH_PRESETS",
    "Binding",
    "BoardFilter",
    "Bound",
    "Chart",
    "ChartDoc",
    "ChartUsage",
    "Dashboard",
    "DashboardDoc",
    "DashboardFilter",
    "DashboardRow",
    "DashboardService",
    "DashboardStar",
    "DashboardSummary",
    "DashboardView",
    "DataExport",
    "FilterBinding",
    "FilterDoc",
    "FilterKind",
    "SkippedFilter",
    "Status",
    "time_range",
]
