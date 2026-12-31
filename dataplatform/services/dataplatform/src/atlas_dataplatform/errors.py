from __future__ import annotations

import socket

from atlas_base import AppError
from atlas_servicekit import ErrorCatalog

from .i18n import t

__all__ = [
    "CATALOG",
    "Conflict",
    "Invalid",
    "NotFound",
    "PlatformError",
    "Unavailable",
    "link_reason",
]


class PlatformError(AppError):
    pass


class Invalid(PlatformError):
    status_code = 422


class NotFound(PlatformError):
    status_code = 404


class Conflict(PlatformError):
    status_code = 409


class Unavailable(PlatformError):
    status_code = 503
    public = True


def link_reason(exc: BaseException | None) -> str:
    match exc:
        case socket.gaierror():
            return t("link.unresolved")
        case TimeoutError():
            return t("link.timedOut")
        case ConnectionRefusedError():
            return t("link.refused")
        case None | ConnectionError() | EOFError():
            return t("link.lost")
        case _:
            return t("link.failed")


CATALOG = ErrorCatalog(
    {
        "BACKFILL_NOT_FOUND": (404, "补数记录不存在"),
        "BACKFILL_OVER": (409, "补数已结束"),
        "BATCH_NOT_FOUND": (404, "批次不存在"),
        "DATE_RANGE": (422, "补数日期范围错误或超出上限"),
        "KMS_UNAVAILABLE": (503, "密钥管理暂时不可用，请稍后重试"),
        "MANIFEST_EMPTY": (422, "导出清单为空"),
        "RUN_ACTIVE": (409, "任务或其下游正在运行，请稍后重试"),
        "RUN_LIVE": (409, "当天更新的运行不能重跑，几分钟后会自动再更新"),
        "RUN_NOT_FOUND": (404, "运行记录不存在"),
        "SOURCE_NOT_FOUND": (404, "业务库不存在"),
        "SOURCE_UNREADABLE": (422, "读取业务库的导出清单失败"),
        "TASK_UNKNOWN": (422, "任务不存在"),
        "TENANT_CLOSED": (409, "企业已关闭，无法开通"),
        "TENANT_NOT_CLOSED": (409, "请先关闭企业再清除数据"),
        "TENANT_WITHOUT_ADMIN": (503, "企业还没有超级管理员"),
        "UPSTREAM_MISSING": (422, "上游数据缺失，需一并补数"),
        "USERCENTER_REFUSED": (503, "用户中心没有接受登记"),
    }
)
