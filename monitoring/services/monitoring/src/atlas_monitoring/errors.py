from __future__ import annotations

from atlas_base import AppError
from atlas_dataviews import ERRORS as VIEW_ERRORS
from atlas_servicekit import ErrorCatalog

__all__ = [
    "CATALOG",
    "Conflict",
    "Forbidden",
    "Invalid",
    "MonitoringError",
    "NotFound",
    "Unauthorized",
    "Unavailable",
]


class MonitoringError(AppError):
    pass


class Invalid(MonitoringError):
    status_code = 422


class Unauthorized(MonitoringError):
    status_code = 401


class Forbidden(MonitoringError):
    status_code = 403


class NotFound(MonitoringError):
    status_code = 404


class Conflict(MonitoringError):
    status_code = 409


class Unavailable(MonitoringError):
    status_code = 503
    public = True


CATALOG = ErrorCatalog(
    {
        **VIEW_ERRORS,
        "ACCOUNT_DISABLED": (401, "账号已停用"),
        "ALERTMANAGER_UNREACHABLE": (503, "Alertmanager 连接失败"),
        "ALERT_ENDED": (409, "告警已恢复，无需静默"),
        "ALERT_FORBIDDEN": (403, "没有「告警配置」角色"),
        "ALERT_NOT_FOUND": (404, "告警不存在"),
        "APP_FORBIDDEN": (403, "企业未开通监控告警，或没有访问权限"),
        "BOT_UNAVAILABLE": (409, "机器人不存在、已停用或类型不符"),
        "CHANNELS_FULL": (409, "通知渠道数量达到上限"),
        "CHANNEL_FIXED": (409, "该渠道由部署配置，不支持修改"),
        "CHANNEL_INVALID": (422, "渠道信息错误，见 message"),
        "CHANNEL_NOT_FOUND": (404, "通知渠道不存在"),
        "MESSAGE_CLOSED": (409, "未接入消息服务"),
        "MESSAGE_REJECTED": ((400, 401, 403, 404, 409, 422), "消息服务拒绝请求，见 message"),
        "MESSAGE_UNAVAILABLE": (503, "消息服务连接失败"),
        "NAME_TAKEN": (409, "名称已存在"),
        "NOTICE_NOT_FOUND": (404, "通知记录不存在，或不能重发"),
        "NOT_LOGGED_IN": (401, "未登录"),
        "OUTLINE_UNCLEAR": (422, "按名称改时说不清是哪一个，或缺少必要的内容，见 message"),
        "OUTLINE_UNKNOWN": (422, "写的数据视图、规则或通知渠道不存在，message 里有哪些可选"),
        "PEOPLE_ONLY": (403, "只有以人为权限的智能体能配告警"),
        "PLATFORM_ONLY": (403, "需要「平台告警配置」角色"),
        "PROMETHEUS_UNREACHABLE": (503, "Prometheus 连接失败"),
        "PROMQL_REFUSED": (422, "PromQL 错误"),
        "PROMTOOL_MISSING": (503, "缺少 promtool，无法检查规则"),
        "RELEASE_BUSY": (409, "上一次发布尚未生效"),
        "RULES_FULL": (409, "告警规则数量达到上限"),
        "RULES_REFUSED": (422, "promtool 检查未通过"),
        "RULES_UNWRITABLE": (503, "规则文件写入 K8s 失败"),
        "RULE_CHANGED": (409, "规则已被其他人修改，请刷新后重试"),
        "RULE_INVALID": (422, "规则校验未通过，details.problems 为具体字段"),
        "RULE_NOT_FOUND": (404, "告警规则不存在，或没有权限查看"),
        "RULE_STATE": (409, "当前状态不支持该操作，见 message"),
        "SILENCE_INVALID": (422, "静默截止日期超出范围"),
        "TENANT_MISMATCH": (401, "登录身份和企业不一致"),
        "UC_NOT_FOUND": (404, "用户不存在"),
        "UC_REJECTED": (400, "用户中心拒绝请求，见 message"),
        "UC_UNAVAILABLE": (503, "用户中心暂时不可用"),
        "VERSION_NOT_FOUND": (404, "版本不存在"),
    }
)
