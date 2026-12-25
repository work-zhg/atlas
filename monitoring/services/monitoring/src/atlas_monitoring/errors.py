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
        "ALERT_ENDED": (409, "告警已经恢复，不用静默"),
        "ALERT_NOT_FOUND": (404, "告警不存在"),
        "ALERTMANAGER_UNREACHABLE": (503, "Alertmanager 连不上"),
        "ANALYTICS_REFUSED": (422, "分析库不接受这段 SQL：写错了，或者超时"),
        "ANALYTICS_STALE": (503, "分析库里的数据太旧"),
        "ANALYTICS_UNREACHABLE": (503, "分析库连不上"),
        "CHANNEL_FIXED": (409, "固定的渠道，由部署配置，不能在页面上改"),
        "CHANNEL_IN_USE": (409, "还有告警配置用着这个渠道"),
        "CHANNEL_INVALID": (422, "渠道填得不对，见 message"),
        "CHANNEL_NOT_FOUND": (404, "通知渠道不存在"),
        "COMPANY_MISSING": (409, "用户中心里没有给平台自己的企业开通「监控告警」"),
        "CONFIG_INVALID": (422, "配置还有没填对的，details.problems 是哪几处"),
        "CONFIG_NOT_FOUND": (404, "告警配置不存在"),
        "CONFIG_RUNNING": (409, "启用着，先停用再删除"),
        "CONFIG_STATE": (409, "现在的状态不能这样做，见 message"),
        "KMS_UNAVAILABLE": (503, "密钥管理暂时不可用"),
        "MESSAGE_CLOSED": (409, "没有接入消息服务"),
        "MESSAGE_REJECTED": ((400, 401, 403, 404, 409, 422), "消息服务没有接受，见 message"),
        "MESSAGE_UNAVAILABLE": (503, "消息服务暂时连不上"),
        "MESSENGER_EXISTS": (409, "刚有人添加了这个渠道的机器人"),
        "MESSENGER_IN_USE": (409, "还有通知渠道用着这个机器人"),
        "MESSENGER_NOT_FOUND": ((404, 409), "这个渠道还没有机器人"),
        "NAME_TAKEN": (409, "已经有同名的"),
        "PROMETHEUS_UNREACHABLE": (503, "Prometheus 连不上"),
        "PROMQL_REFUSED": (422, "Prometheus 不接受这句 PromQL"),
        "PROMTOOL_MISSING": (503, "没有 promtool，规则没法检查"),
        "RELEASE_BUSY": (409, "上一次发布还在等 Prometheus 换上新规则"),
        "RESULT_SHAPE": (422, "查询结果和配置的维度、值对不上，见 message"),
        "RULES_REFUSED": (422, "promtool 检查没通过"),
        "RULES_UNWRITABLE": (503, "规则文件写不进 K8s"),
        "SQL_CLOSED": (409, "还没有分析库，只能写 PromQL"),
        "SQL_NOT_ALLOWED": (422, "这段 SQL 不能用：只能是一条查询，只能查开放的表"),
        "TOO_MANY_SERIES": (422, "时间序列超过总上限"),
        "UC_UNAVAILABLE": (503, "用户中心暂时不可用"),
        "VERSION_NOT_FOUND": (404, "没有这一版"),
    }
)
