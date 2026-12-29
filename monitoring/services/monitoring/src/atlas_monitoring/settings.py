from __future__ import annotations

import re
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


def _table_name(value: str) -> str:
    if not re.fullmatch(r"[A-Za-z_]\w*\.[A-Za-z_]\w*", value):
        raise ValueError(t("settings.badTable"))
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
    #: 分析库的只读账号：只看得到开放给告警的表，算力单独一份
    analytics_user: SecretStr | None = None
    analytics_password: SecretStr | None = None
    #: 运维群机器人的地址：固定的那个渠道，没对上路由的都发到这里
    ops_bot_url: SecretStr | None = None
    #: 发邮件用的口令；不要口令的邮件服务器不配
    smtp_password: SecretStr | None = None
    #: promtool 在哪：检查规则文件用，版本要和 Prometheus 的一致（镜像里自带）
    promtool: str = "promtool"

    #: 调 KMS 时的调用方编码
    kms_caller: str = code_default("monitoring")
    #: 规则文件在 ConfigMap 里叫什么
    rules_file: str = code_default("business.yaml")

    kms_url: str = param(
        "http://127.0.0.1:8110",
        name="kms.url",
        restart=True,
        description=t("param.kmsUrl"),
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

    analytics_host: str = param(
        "",
        name="analytics.host",
        restart=True,
        description=t("param.analyticsHost"),
    )
    analytics_port: int = param(
        9030, name="analytics.query_port", restart=True, description=t("param.analyticsPort")
    )
    analytics_schemas: list[str] = param(
        ["dw"], name="analytics.schemas", description=t("param.analyticsSchemas")
    )
    analytics_progress: Annotated[str, AfterValidator(_table_name)] = param(
        "dw.realtime_progress",
        name="analytics.progress_table",
        description=t("param.analyticsProgress"),
    )
    query_timeout_s: int = param(
        10, name="query.timeout_s", ge=1, le=60, description=t("param.queryTimeout")
    )
    query_max_rows: int = param(
        1000, name="query.max_rows", ge=1, le=10_000, description=t("param.queryMaxRows")
    )
    query_max_lag_s: int = param(
        300,
        name="query.max_lag_s",
        ge=30,
        description=t("param.queryMaxLag"),
    )
    query_stale_runs: int = param(
        3,
        name="query.stale_runs",
        ge=0,
        le=12,
        description=t("param.queryStaleRuns"),
    )
    max_series: int = param(
        3000,
        name="query.max_series",
        ge=100,
        description=t("param.maxSeries"),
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
    page_url: str = param(
        "",
        name="notify.page_url",
        description=t("param.pageUrl"),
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

    @property
    def sql_open(self) -> bool:
        return bool(self.analytics_host)


@lru_cache
def get_settings() -> MonitoringSettings:
    return MonitoringSettings()
