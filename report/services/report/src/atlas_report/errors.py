"""错误。接口统一翻译为 `{code, message, details, request_id}`（atlas_servicekit.errors）。

★ 取数取不到不是错误：取数接口回 200 和一个原因（query/model.py 的 QueryFailure），
  每张图各自说明，看板其他部分照常。这里的错误是请求本身不对或依赖不可用。
"""

from __future__ import annotations

from atlas_base import AppError

__all__ = [
    "Conflict",
    "Forbidden",
    "Invalid",
    "NotFound",
    "ReportError",
    "SourceUnreachable",
    "Unauthorized",
    "Unavailable",
]


class ReportError(AppError):
    """业务错误的基类；怎么翻译成响应见 atlas_servicekit.errors。"""


class Invalid(ReportError):
    status_code = 422


class Unauthorized(ReportError):
    status_code = 401


class Forbidden(ReportError):
    status_code = 403


class NotFound(ReportError):
    status_code = 404


class Conflict(ReportError):
    status_code = 409


class Unavailable(ReportError):
    """依赖不可用：用户中心、KMS 连不上。用户处理不了，只说系统忙，原文进日志。"""

    status_code = 503


class SourceUnreachable(Unavailable):
    """企业自己的分析库连不上：地址、口令、防火墙是企业管的，原因要告诉他。"""

    public = True

    def __init__(self, name: str, reason: str) -> None:
        super().__init__("CONNECTION_UNREACHABLE", f"分析库「{name}」{reason}")
