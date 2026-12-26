from __future__ import annotations

from atlas_base import AppError
from atlas_servicekit import ErrorCatalog

__all__ = ["CATALOG", "Conflict", "Invalid", "MonitoringError", "NotFound", "Unavailable"]


class MonitoringError(AppError):
    pass


class Invalid(MonitoringError):
    status_code = 422


class NotFound(MonitoringError):
    status_code = 404


class Conflict(MonitoringError):
    status_code = 409


class Unavailable(MonitoringError):
    status_code = 503
    public = True


CATALOG = ErrorCatalog(
    {
        "ALERT_ENDED": (409, "告警已恢复，无需静默"),
        "ALERT_NOT_FOUND": (404, "告警不存在"),
        "ALERTMANAGER_UNREACHABLE": (503, "Alertmanager 连接失败"),
        "ANALYTICS_REFUSED": (422, "SQL 执行错误或超时"),
        "ANALYTICS_STALE": (503, "数据源的数据已延迟"),
        "ANALYTICS_UNREACHABLE": (503, "数据源连接失败"),
        "CHANNEL_FIXED": (409, "该渠道由部署配置，不支持修改"),
        "CHANNEL_IN_USE": (409, "渠道正在被告警规则使用"),
        "CHANNEL_INVALID": (422, "渠道信息错误，见 message"),
        "CHANNEL_NOT_FOUND": (404, "通知渠道不存在"),
        "COMPANY_MISSING": (409, "平台企业未开通「监控告警」"),
        "CONFIG_INVALID": (422, "规则校验未通过，details.problems 为具体字段"),
        "CONFIG_NOT_FOUND": (404, "告警规则不存在"),
        "CONFIG_RUNNING": (409, "请先停用再删除"),
        "CONFIG_STATE": (409, "当前状态不支持该操作，见 message"),
        "KMS_UNAVAILABLE": (503, "密钥管理暂时不可用"),
        "MESSAGE_CLOSED": (409, "未接入消息服务"),
        "MESSAGE_REJECTED": ((400, 401, 403, 404, 409, 422), "消息服务拒绝请求，见 message"),
        "MESSAGE_UNAVAILABLE": (503, "消息服务连接失败"),
        "MESSENGER_EXISTS": (409, "该平台的机器人已存在"),
        "MESSENGER_IN_USE": (409, "机器人正在被通知渠道使用"),
        "MESSENGER_NOT_FOUND": ((404, 409), "该平台未添加机器人"),
        "NAME_TAKEN": (409, "名称已存在"),
        "PROMETHEUS_UNREACHABLE": (503, "Prometheus 连接失败"),
        "PROMQL_REFUSED": (422, "PromQL 错误"),
        "PROMTOOL_MISSING": (503, "缺少 promtool，无法检查规则"),
        "RELEASE_BUSY": (409, "上一次发布尚未生效"),
        "RESULT_SHAPE": (422, "查询结果与分组字段、数值字段不一致，见 message"),
        "RULES_REFUSED": (422, "promtool 检查未通过"),
        "RULES_UNWRITABLE": (503, "规则文件写入 K8s 失败"),
        "SQL_CLOSED": (409, "未配置数据源，只能使用 PromQL"),
        "SQL_NOT_ALLOWED": (422, "SQL 不符合要求：只支持一条查询，只能查询已开放的表"),
        "TOO_MANY_SERIES": (422, "时间序列超过总上限"),
        "UC_UNAVAILABLE": (503, "用户中心暂时不可用"),
        "VERSION_NOT_FOUND": (404, "版本不存在"),
    }
)
