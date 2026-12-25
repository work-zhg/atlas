"""错误。接口统一翻译为 `{code, message, details, request_id}`（atlas_servicekit.errors）。

★ 取数取不到不是错误：取数接口回 200 和一个原因（query/model.py 的 QueryFailure），
  每张图各自说明，看板其他部分照常。这里的错误是请求本身不对或依赖不可用。
"""

from __future__ import annotations

from atlas_base import AppError
from atlas_servicekit import ErrorCatalog
from atlas_ucclient import FORWARDED_CODES

__all__ = [
    "CATALOG",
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


#: 这个服务会回的错误码。发出去以后不改名、不改含义（atlas_servicekit.ErrorCatalog）
CATALOG = ErrorCatalog(
    {
        **FORWARDED_CODES,
        "ACCOUNT_DISABLED": (401, "账号已停用"),
        "APP_FORBIDDEN": (403, "没有使用「报表平台」的权限"),
        "BAD_TIME_FIELD": (422, "时间字段要选日期类的字段"),
        "CHART_NOT_FOUND": (404, "图已被删除"),
        "COLUMN_NOT_FOUND": (404, "分析库的表里没有这一列"),
        "CONNECTION_IN_USE": (409, "还有数据集建在这个分析库上，不能删"),
        "CONNECTION_KIND_MISMATCH": (422, "指标库没有表；关系库不能用 PromQL"),
        "CONNECTION_NOT_FOUND": (404, "分析库不存在或已被删除"),
        "CONNECTION_PROVIDED": (403, "平台提供的分析库不能修改、不能删除"),
        "CONNECTION_REGISTERING": (409, "同一个连接正在登记，或者名字和别的平台连接重了"),
        "CONNECTION_REVOKED": (409, "平台停用了这个分析库"),
        "CONNECTION_TEST_FAILED": (422, "分析库连不上或权限不对；details.report 是每一项的结果"),
        "CONNECTION_UNREACHABLE": (503, "分析库连不上"),
        "DASHBOARD_FORBIDDEN": (403, "只有看板的主人和报表管理员能改、能删"),
        "DASHBOARD_NOT_FOUND": (404, "看板不存在、已被删除，或者还是别人的草稿"),
        "DATASET_IN_USE": (409, "还有图在用这个数据集，不能删"),
        "DATASET_NOT_FOUND": (404, "数据集不存在或已被删除"),
        "DUPLICATE_LABEL": (422, "两个字段的显示名重复"),
        "DUPLICATE_METRIC": (422, "两个指标的名称重复"),
        "EXPR_INVALID": (422, "指标的公式不对；details 里是错在哪里"),
        "FIELD_CHANGED": (422, "字段在分析库里找不到了，不能用在指标里"),
        "FIELD_EXISTS": (409, "这一列已经在数据集里了"),
        "FIELD_KIND_FIXED": (422, "指标库的数据集，字段只能改显示名和隐藏"),
        "FIELD_NOT_FOUND": (404, "字段不存在或已被删除"),
        "FILTER_FIELD_REQUIRED": (422, "维度筛选器要选一个字段"),
        "FILTER_TITLE_REQUIRED": (422, "筛选器要有标题"),
        "KMS_UNAVAILABLE": (503, "密钥管理服务暂时连不上"),
        "MANAGER_ONLY": (403, "只有报表管理员能做"),
        "METRICS_BROKEN": (422, "改字段会让已有的指标算不出来；details 里是哪些"),
        "METRIC_NOT_FOUND": (404, "指标不存在或已被删除"),
        "NAME_REQUIRED": (422, "要填名称"),
        "NAME_TAKEN": (409, "名称已被占用"),
        "NOT_LOGGED_IN": (401, "请先登录"),
        "NO_DATA_PERMISSION": (403, "没有数据集的查看权限；details 里是找谁开通"),
        "PASSWORD_REQUIRED": (422, "要填密码"),
        "PRESET_READONLY": (403, "系统预置的数据集、看板不能改，也不能删"),
        "ROLLUP_REQUIRED": (422, "PromQL 的指标要选汇总方式"),
        "TABLE_NOT_FOUND": (404, "分析库里没有这张表"),
        "TENANT_MISMATCH": (401, "请求头里的企业和用户所属的不一致"),
        "TIME_GRAIN_REQUIRED": (422, "要选时间粒度：这张表是按日还是按月的"),
        "UC_NOT_FOUND": (404, "用户中心里没有这个对象"),
        "UC_REGISTER_FAILED": (400, "在用户中心登记这个私有数据集失败"),
        "UC_REJECTED": (400, "用户中心拒绝了请求"),
        "UC_UNAVAILABLE": (503, "用户中心暂时不可用"),
        "UC_UNREGISTER_FAILED": (400, "在用户中心注销这个数据集失败"),
        "UNKNOWN_FIELD": (422, "数据集里没有这个字段"),
        "VERSION_CONFLICT": (409, "刚被别人改过，刷新后再改"),
    }
)
