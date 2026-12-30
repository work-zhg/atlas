from __future__ import annotations

from atlas_base import AppError
from atlas_servicekit import ErrorCatalog
from atlas_ucclient import FORWARDED_CODES

from .i18n import t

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
    pass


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
    status_code = 503


class SourceUnreachable(Unavailable):
    public = True

    def __init__(self, name: str, reason: str) -> None:
        super().__init__(
            "CONNECTION_UNREACHABLE",
            t("source.unavailable", name=name, reason=reason),
        )


CATALOG = ErrorCatalog(
    {
        **FORWARDED_CODES,
        "ACCOUNT_DISABLED": (401, "账号已停用"),
        "APP_FORBIDDEN": (403, "无「报表平台」访问权限"),
        "BAD_TIME_FIELD": (422, "时间字段必须为日期字段"),
        "CHART_NOT_FOUND": (404, "图表已被删除"),
        "COLUMN_NOT_FOUND": (404, "数据表中没有该字段"),
        "CONNECTION_IN_USE": (409, "数据源正被数据集使用，无法删除"),
        "CONNECTION_KIND_MISMATCH": (422, "数据源类型与数据集类型不匹配"),
        "CONNECTION_NOT_FOUND": (404, "数据源不存在或已被删除"),
        "CONNECTION_PROVIDED": (403, "平台提供的数据源不能修改或删除"),
        "CONNECTION_REGISTERING": (409, "连接正在登记，或名称与其他平台连接重复"),
        "CONNECTION_REVOKED": (409, "数据源已被平台停用"),
        "CONNECTION_TEST_FAILED": (422, "数据源连接测试失败；details.report 为测试结果"),
        "CONNECTION_UNREACHABLE": (503, "数据源连接失败"),
        "DASHBOARD_FORBIDDEN": (403, "仅看板负责人和报表管理员可以修改和删除"),
        "DASHBOARD_NOT_FOUND": (404, "看板不存在或已被删除"),
        "DATASET_IN_USE": (409, "数据集正被图表使用，无法删除"),
        "DATASET_NOT_FOUND": (404, "数据集不存在或已被删除"),
        "DUPLICATE_LABEL": (422, "字段显示名重复"),
        "DUPLICATE_METRIC": (422, "指标名称重复"),
        "EXPR_INVALID": (422, "指标表达式错误；details 为错误位置"),
        "FIELD_CHANGED": (422, "字段已不存在，不能用于指标"),
        "FIELD_EXISTS": (409, "字段已在数据集中"),
        "FIELD_KIND_FIXED": (422, "PromQL 数据集的字段仅可修改显示名和隐藏"),
        "FIELD_NOT_FOUND": (404, "字段不存在或已被删除"),
        "FILTER_FIELD_REQUIRED": (422, "请为筛选器选择字段"),
        "FILTER_TITLE_REQUIRED": (422, "请输入筛选器标题"),
        "KMS_UNAVAILABLE": (503, "密钥管理暂时不可用"),
        "MANAGER_ONLY": (403, "需要报表管理员权限"),
        "METRICS_BROKEN": (422, "修改后部分指标无法计算；details 为指标列表"),
        "METRIC_NOT_FOUND": (404, "指标不存在或已被删除"),
        "NAME_REQUIRED": (422, "请输入名称"),
        "NAME_TAKEN": (409, "名称已被占用"),
        "NOT_LOGGED_IN": (401, "请先登录"),
        "NO_DATA_PERMISSION": (403, "无数据集查看权限；details 为可授权的联系人"),
        "OUTLINE_BAD_CHART": (422, "图表的类型、维度和指标不匹配；报错内容为原因"),
        "OUTLINE_UNCLEAR": (422, "名称对应多个对象，或缺少必要的内容"),
        "OUTLINE_UNKNOWN": (422, "名称不存在；报错内容列出可用的名称"),
        "OUTLINE_VALUES_UNREAD": (422, "读取维度的取值失败，无法核对筛选值"),
        "PASSWORD_REQUIRED": (422, "请输入密码"),
        "PEOPLE_ONLY": (403, "仅限以用户本人的权限调用"),
        "PRESET_READONLY": (403, "系统预置的数据集和看板不能修改或删除"),
        "ROLLUP_REQUIRED": (422, "请选择汇总方式"),
        "TABLE_NOT_FOUND": (404, "数据源中没有该数据表"),
        "TENANT_MISMATCH": (401, "请求中的企业与用户所属企业不一致"),
        "TIME_GRAIN_REQUIRED": (422, "请选择时间粒度（按日或按月）"),
        "UC_NOT_FOUND": (404, "用户中心中不存在该对象"),
        "UC_REGISTER_FAILED": (400, "用户中心登记数据集失败"),
        "UC_REJECTED": (400, "用户中心拒绝了请求"),
        "UC_UNAVAILABLE": (503, "用户中心暂时不可用"),
        "UC_UNREGISTER_FAILED": (400, "用户中心注销数据集失败"),
        "UNKNOWN_FIELD": (422, "数据集中没有该字段"),
        "VERSION_CONFLICT": (409, "已被其他人修改，请刷新后重试"),
    }
)
