from __future__ import annotations

from datetime import time
from functools import lru_cache
from typing import Annotated, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from atlas_appconfig import code_default, param
from atlas_base import LOCALES, SOURCE_LOCALE
from atlas_servicekit import ServiceSettings
from pydantic import AfterValidator, SecretStr
from pydantic_settings import SettingsConfigDict

from .i18n import t

__all__ = ["MonitoringSettings", "day_hours", "get_settings"]


def _known_timezone(value: str) -> str:
    try:
        ZoneInfo(value)
    except ZoneInfoNotFoundError as exc:
        raise ValueError(t("settings.badTimezone", value=value)) from exc
    return value


def _known_locale(value: str) -> str:
    if value not in LOCALES:
        raise ValueError(t("settings.badLocale", value=value, locales=list(LOCALES)))
    return value


def day_hours(value: str) -> tuple[time, time]:
    start, _, end = value.partition("-")
    begin, until = time.fromisoformat(start.strip()), time.fromisoformat(end.strip())
    if begin >= until:
        raise ValueError(t("settings.badHours"))
    return begin, until


def _hours(value: str) -> str:
    day_hours(value)
    return value


class MonitoringSettings(ServiceSettings):
    config_name = "monitoring"
    model_config = SettingsConfigDict(env_prefix="ATLAS_MONITORING_")

    http_port: int = 8150

    #: 监控告警库：配置和每一版、通知渠道、告警历史、要发的和发过的通知
    database_url: str = "postgresql+asyncpg://atlas:atlas@localhost:5433/atlas_monitoring"
    #: 运营接口（/ops/v1）的签名密钥，和运营中心里登记本服务时的一致。空 = 没启用（一律 403）
    ops_api_key: SecretStr | None = None
    #: Alertmanager 转告警时带的令牌（它那边写在 webhook 的 authorization 里）。空 = 不收
    alert_token: SecretStr | None = None
    #: 运维群机器人的地址：固定的那个渠道，没对上路由的都发到这里
    ops_bot_url: SecretStr | None = None
    #: 发邮件用的口令；不要口令的邮件服务器不配
    smtp_password: SecretStr | None = None
    #: 数据视图的只读账号（告警用的那一个）的口令。空 = 没有分析库，只能用监控指标建规则
    view_password: SecretStr | None = None
    #: promtool 在哪：检查规则文件用，版本要和 Prometheus 的一致（镜像里自带）
    promtool: str = "promtool"

    #: 规则文件在 ConfigMap 里叫什么
    rules_file: str = code_default("business.yaml")

    views_host: str = param("", name="views.host", description=t("param.viewsHost"))
    views_port: int = param(
        9030, name="views.port", ge=1, le=65535, description=t("param.viewsPort")
    )
    views_account: str = param(
        "view_alert", name="views.account", description=t("param.viewsAccount")
    )
    prometheus_url: str = param(
        "http://127.0.0.1:9090",
        name="prometheus.base_url",
        restart=True,
        description=t("param.prometheusUrl"),
    )
    alertmanager_url: str = param(
        "http://127.0.0.1:9093",
        name="alertmanager.base_url",
        restart=True,
        description=t("param.alertmanagerUrl"),
    )
    rules_namespace: str = param(
        "atlas-observability",
        name="rules.namespace",
        restart=True,
        description=t("param.rulesNamespace"),
    )
    rules_configmap: str = param(
        "atlas-business-rules",
        name="rules.configmap",
        restart=True,
        description=t("param.rulesConfigmap"),
    )
    release_timeout_s: int = param(
        180,
        name="rules.release_timeout_s",
        ge=60,
        description=t("param.releaseTimeout"),
    )

    query_timeout_s: int = param(
        10, name="query.timeout_s", ge=1, le=60, description=t("param.queryTimeout")
    )

    timezone: Annotated[str, AfterValidator(_known_timezone)] = param(
        "Asia/Shanghai",
        name="notify.timezone",
        description=t("param.timezone"),
    )
    notify_hours: Annotated[str, AfterValidator(_hours)] = param(
        "09:00-21:00", name="notify.day_hours", description=t("param.notifyHours")
    )
    ops_bot_format: Literal["feishu", "dingtalk", "wecom"] = param(
        "feishu", name="notify.ops_bot_format", description=t("param.opsBotFormat")
    )
    ops_locale: Annotated[str, AfterValidator(_known_locale)] = param(
        SOURCE_LOCALE,
        name="notify.ops_locale",
        description=t("param.opsLocale"),
    )
    message_url: str = param(
        "",
        name="message.base_url",
        description=t("param.messageUrl"),
    )
    uc_base_url: str = param(
        "http://127.0.0.1:8030",
        name="uc.base_url",
        description=t("param.ucUrl"),
    )
    uc_app_code: str = param(
        "monitoring",
        name="uc.app_code",
        restart=True,
        description=t("param.ucAppCode"),
    )
    authz_ttl_s: int = param(30, name="authz.ttl_s", ge=0, le=3600, description=t("param.authzTtl"))
    biz_page_url: str = param(
        "",
        name="biz.page_url",
        description=t("param.bizPageUrl"),
    )
    biz_max_rules: int = param(
        50, name="biz.max_rules", ge=1, le=1000, description=t("param.bizMaxRules")
    )
    biz_max_objects: int = param(
        200, name="biz.max_objects", ge=1, le=2000, description=t("param.bizMaxObjects")
    )
    biz_max_channels: int = param(
        20, name="biz.max_channels", ge=1, le=200, description=t("param.bizMaxChannels")
    )
    biz_notices_per_hour: int = param(
        60, name="biz.notices_per_hour", ge=1, le=5000, description=t("param.bizNoticesPerHour")
    )
    biz_query_timeout_s: int = param(
        10, name="biz.query_timeout_seconds", ge=1, le=60, description=t("param.bizQueryTimeout")
    )
    biz_query_parallel: int = param(
        10,
        name="biz.query_parallel",
        ge=1,
        le=100,
        restart=True,
        description=t("param.bizQueryParallel"),
    )
    biz_tenant_parallel: int = param(
        2,
        name="biz.tenant_parallel",
        ge=1,
        le=100,
        description=t("param.bizTenantParallel"),
    )
    history_keep_days: int = param(
        180, name="history.keep_days", ge=30, description=t("param.historyKeepDays")
    )
    smtp_host: str = param("", name="smtp.host", description=t("param.smtpHost"))
    smtp_port: int = param(465, name="smtp.port", description=t("param.smtpPort"))
    smtp_tls: Literal["ssl", "starttls", "none"] = param(
        "ssl", name="smtp.tls", description=t("param.smtpTls")
    )
    smtp_user: str = param("", name="smtp.user", description=t("param.smtpUser"))
    smtp_sender: str = param("", name="smtp.sender", description=t("param.smtpSender"))


@lru_cache
def get_settings() -> MonitoringSettings:
    return MonitoringSettings()
