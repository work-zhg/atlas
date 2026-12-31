from __future__ import annotations

from atlas_base import AppError
from atlas_dataviews import ERRORS as VIEW_ERRORS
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
        **VIEW_ERRORS,
        "ACCOUNT_DISABLED": (401, "账号已停用"),
        "APP_FORBIDDEN": (403, "无「报表平台」访问权限"),
        "CHART_NOT_FOUND": (404, "图表已被删除"),
        "CONNECTION_KIND_MISMATCH": (422, "数据源类型与数据集类型不匹配"),
        "CONNECTION_NOT_FOUND": (404, "数据源不存在或已被删除"),
        "CONNECTION_REQUIRED": (422, "没有写是哪个数据源"),
        "CONNECTION_TEST_FAILED": (422, "数据源连接测试失败；details.report 为测试结果"),
        "CONNECTION_UNREACHABLE": (503, "数据源连接失败"),
        "DASHBOARD_FORBIDDEN": (403, "只有看板负责人和有「报表配置」角色的人能修改、删除"),
        "DASHBOARD_NOT_FOUND": (404, "看板不存在或已被删除"),
        "DATASET_NOT_FOUND": (404, "数据集不存在或已被删除"),
        "DUPLICATE_COLUMN": (422, "查询结果里有同名的列"),
        "DUPLICATE_LABEL": (422, "字段显示名重复"),
        "DUPLICATE_METRIC": (422, "指标名称重复"),
        "EXPR_INVALID": (422, "指标写得不对，details 里有是哪个指标、错在第几个字"),
        "FILTER_FIELD_REQUIRED": (422, "请为筛选器选择字段"),
        "FILTER_TITLE_REQUIRED": (422, "请输入筛选器标题"),
        "KMS_UNAVAILABLE": (503, "密钥管理暂时不可用"),
        "MANAGER_ONLY": (403, "没有「报表配置」角色"),
        "METRIC_NOT_FOUND": (404, "指标不存在或已被删除"),
        "METRIC_REQUIRED": (422, "PromQL 数据集至少要有一个指标"),
        "NAME_REQUIRED": (422, "请输入名称"),
        "NAME_TAKEN": (409, "名称已被占用"),
        "NOT_LOGGED_IN": (401, "请先登录"),
        "NO_DATA_PERMISSION": (403, "无数据集查看权限；details 为可授权的联系人"),
        "ORIGIN_FIXED": (422, "数据集不能换数据来源"),
        "OUTLINE_BAD_CHART": (422, "图表的类型、维度和指标不匹配；报错内容为原因"),
        "OUTLINE_UNCLEAR": (422, "名称对应多个对象，或缺少必要的内容"),
        "OUTLINE_UNKNOWN": (422, "名称不存在；报错内容列出可用的名称"),
        "OUTLINE_VALUES_UNREAD": (422, "读取维度的取值失败，无法核对筛选值"),
        "OWNER_ONLY": (403, "只有数据集的 Owner 能把私有改成公开"),
        "PASSWORD_REQUIRED": (422, "请输入密码"),
        "PEOPLE_ONLY": (403, "仅限以用户本人的权限调用"),
        "PLATFORM_ONLY": (403, "没有「平台报表配置」角色"),
        "PRESET_READONLY": (403, "系统预置的数据集和看板不能修改或删除"),
        "SQL_REFUSED": (422, "查询不能执行，见 message，details.line 是第几行"),
        "TENANT_MISMATCH": (401, "请求中的企业与用户所属企业不一致"),
        "TOO_MANY_METRICS": (422, "指标数量超过上限"),
        "UC_NOT_FOUND": (404, "用户中心中不存在该对象"),
        "UC_REGISTER_FAILED": (400, "用户中心登记数据集失败"),
        "UC_REJECTED": (400, "用户中心拒绝了请求"),
        "UC_UNAVAILABLE": (503, "用户中心暂时不可用"),
        "UC_UNREGISTER_FAILED": (400, "用户中心注销数据集失败"),
        "VERSION_CONFLICT": (409, "已被其他人修改，请刷新后重试"),
    }
)
