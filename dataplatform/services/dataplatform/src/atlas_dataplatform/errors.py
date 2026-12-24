"""错误。接口统一翻译为 `{code, message, details, request_id}`（和其他服务同一种格式）。

★ 任务跑失败不是这里的错误：那是一次运行的结果（runs/model.py 的 FailureKind），记进运行表。
"""

from __future__ import annotations

from atlas_base import AppError
from atlas_servicekit import ErrorCatalog

__all__ = ["CATALOG", "Conflict", "Invalid", "NotFound", "PlatformError", "Unavailable"]


class PlatformError(AppError):
    """业务错误的基类；怎么翻译成响应见 atlas_servicekit.errors。"""


class Invalid(PlatformError):
    status_code = 422


class NotFound(PlatformError):
    status_code = 404


class Conflict(PlatformError):
    status_code = 409


class Unavailable(PlatformError):
    """依赖不可用：分析库、KMS、报表平台连不上。可以重做。

    ★ 原因照实说：这些接口只给平台的运维人员用，哪一个连不上正是他要知道的。
    """

    status_code = 503
    public = True


#: 这个服务会回的错误码。发出去以后不改名、不改含义（atlas_servicekit.ErrorCatalog）
CATALOG = ErrorCatalog(
    {
        "BACKFILL_NOT_FOUND": (404, "这次补数据不存在"),
        "BACKFILL_OVER": (409, "这次补数据已经结束了"),
        "BATCH_NOT_FOUND": (404, "这个批次不存在"),
        "DATE_RANGE": (422, "补数据的日期范围不对，或一次补得太多"),
        "KMS_UNAVAILABLE": (503, "密钥管理暂时不可用，请稍后再登记"),
        "MANIFEST_EMPTY": (422, "导出清单是空的"),
        "READER_KEY_MISSING": (503, "没有配置往报表平台登记连接的密钥"),
        "REPORT_REFUSED": (503, "报表平台没有接受连接的登记"),
        "REPORT_UNREACHABLE": (503, "报表平台连不上"),
        "RUN_ACTIVE": (409, "它或它的下游正在跑，等跑完再重跑"),
        "RUN_NOT_FOUND": (404, "这次运行不存在"),
        "SOURCE_NOT_FOUND": (404, "业务库不存在"),
        "SOURCE_UNREADABLE": (422, "读不到业务库的导出清单"),
        "TASK_UNKNOWN": (422, "没有这些任务"),
        "TENANT_CLOSED": (409, "这个企业已经关闭，不能再开通"),
        "TENANT_NOT_CLOSED": (409, "先关闭，再清数据"),
        "UPSTREAM_MISSING": (422, "上游这几天还没有数据，要一起补"),
    }
)
