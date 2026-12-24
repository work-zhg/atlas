"""监控告警平台的设置（环境变量前缀 ATLAS_MONITORING_），分三类（atlas_appconfig/live.py）：

部署配置   库、签名密钥、Alertmanager 转告警时带的令牌、分析库的只读账号、运维群机器人的地址
代码里定的 在 KMS 登记的编码、规则文件叫什么
系统参数   其余（param 字段）：Prometheus 等的地址、一段 SQL 最多跑几秒、几点到几点发通知……
           ★ 不从环境变量读；部署时的初始值见 deploy/local/params/monitoring.json
"""

from __future__ import annotations

import re
from datetime import time
from functools import lru_cache
from typing import Annotated, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from atlas_appconfig import code_default, param
from atlas_servicekit import ServiceSettings
from pydantic import AfterValidator, SecretStr
from pydantic_settings import SettingsConfigDict

__all__ = ["MonitoringSettings", "day_hours", "get_settings"]


def _known_timezone(value: str) -> str:
    try:
        ZoneInfo(value)
    except ZoneInfoNotFoundError as exc:  # 它是 KeyError，pydantic 只收 ValueError
        raise ValueError(f"未知的时区：{value}") from exc
    return value


def day_hours(value: str) -> tuple[time, time]:
    """「09:00-21:00」→ (9:00, 21:00)。"""
    start, _, end = value.partition("-")
    begin, until = time.fromisoformat(start.strip()), time.fromisoformat(end.strip())
    if begin >= until:
        raise ValueError("开始时间要早于结束时间，写成 09:00-21:00")
    return begin, until


def _hours(value: str) -> str:
    day_hours(value)
    return value


def _table_name(value: str) -> str:
    # 这个名字会拼进 SQL
    if not re.fullmatch(r"[A-Za-z_]\w*\.[A-Za-z_]\w*", value):
        raise ValueError("写成「库名.表名」")
    return value


class MonitoringSettings(ServiceSettings):
    config_name = "monitoring"
    model_config = SettingsConfigDict(env_prefix="ATLAS_MONITORING_")

    http_port: int = 8150

    # ══════════════════════════════════════════ 部署配置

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

    # ══════════════════════════════════════════ 代码里定的

    #: 调 KMS 时的调用方编码
    kms_caller: str = code_default("monitoring")
    #: 群机器人的地址（deploy/local/kms-keys.json 建）
    kms_key: str = code_default("monitoring.bot-url")
    #: 规则文件在 ConfigMap 里叫什么
    rules_file: str = code_default("business.yaml")

    # ══════════════════════════════════════════ 系统参数

    kms_url: str = param(
        "http://127.0.0.1:8110",
        name="kms.url",
        restart=True,
        description="KMS 的地址（只在集群内）",
    )
    prometheus_url: str = param(
        "http://127.0.0.1:9090",
        name="prometheus.base_url",
        restart=True,
        description="Prometheus 的地址（只在集群内）",
    )
    alertmanager_url: str = param(
        "http://127.0.0.1:9093",
        name="alertmanager.base_url",
        restart=True,
        description="Alertmanager 的地址（只在集群内）：静默基础告警、核对正在触发的",
    )
    rules_namespace: str = param(
        "atlas-observability",
        name="rules.namespace",
        restart=True,
        description="Prometheus 在哪个命名空间：业务规则写进那里的 ConfigMap",
    )
    rules_configmap: str = param(
        "atlas-business-rules",
        name="rules.configmap",
        restart=True,
        description="业务规则写进哪个 ConfigMap。本服务只有改这一个的权限",
    )
    release_timeout_s: int = param(
        180,
        name="rules.release_timeout_s",
        ge=60,
        description="发布以后多久（秒）Prometheus 还没换上新规则，就放回上一版",
    )

    # ── 查询
    analytics_host: str = param(
        "",
        name="analytics.host",
        restart=True,
        description="分析库 StarRocks 入口节点的地址。留空 = 还没有分析库，只能写 PromQL",
    )
    analytics_port: int = param(
        9030, name="analytics.query_port", restart=True, description="查询端口（MySQL 协议）"
    )
    analytics_schemas: list[str] = param(
        ["dw"], name="analytics.schemas", description="SQL 能查哪几个库里的表"
    )
    analytics_progress: Annotated[str, AfterValidator(_table_name)] = param(
        "dw.realtime_progress",
        name="analytics.progress_table",
        description="实时同步的进度表：table_name 哪张表、synced_at 数据到几点了。由数据平台写",
    )
    query_timeout_s: int = param(
        10, name="query.timeout_s", ge=1, le=60, description="一次查询最多跑几秒，超过就停"
    )
    query_max_rows: int = param(
        1000, name="query.max_rows", ge=1, le=10_000, description="一段 SQL 最多返回几行"
    )
    query_max_lag_s: int = param(
        300,
        name="query.max_lag_s",
        ge=30,
        description="分析库的数据最多晚多久（秒）。晚得更多就算没跑成，不拿旧数判断",
    )
    query_stale_runs: int = param(
        3,
        name="query.stale_runs",
        ge=0,
        le=12,
        description="没跑成时，上一次的结果最多顶几次；再久就撤掉，由「业务告警失灵」来叫人",
    )
    max_series: int = param(
        3000,
        name="query.max_series",
        ge=100,
        description="全部 SQL 指标加起来最多几条时间序列（行数 × 值的个数）",
    )

    # ── 通知
    timezone: Annotated[str, AfterValidator(_known_timezone)] = param(
        "Asia/Shanghai",
        name="notify.timezone",
        description="通知时段、消息里的时间按哪个时区（IANA 时区名）",
    )
    notify_hours: Annotated[str, AfterValidator(_hours)] = param(
        "09:00-21:00", name="notify.day_hours", description="「白天」是几点到几点"
    )
    ops_bot_format: Literal["feishu", "dingtalk", "wecom"] = param(
        "feishu", name="notify.ops_bot_format", description="运维群的机器人是哪一家的"
    )
    page_url: str = param(
        "",
        name="notify.page_url",
        description="页面的完整地址，如 https://example.com/monitoring-ops-ui；写进消息里，留空不写",
    )
    history_keep_days: int = param(
        180, name="history.keep_days", ge=30, description="告警历史、通知记录留多少天"
    )
    smtp_host: str = param("", name="smtp.host", description="发邮件的服务器。留空 = 不能发邮件")
    smtp_port: int = param(465, name="smtp.port", description="邮件服务器的端口")
    smtp_tls: Literal["ssl", "starttls", "none"] = param(
        "ssl", name="smtp.tls", description="怎么加密：ssl（多为 465）、starttls（多为 587）、none"
    )
    smtp_user: str = param("", name="smtp.user", description="登录邮件服务器的账号；不用登录就留空")
    smtp_sender: str = param("", name="smtp.sender", description="发件人的地址")

    @property
    def sql_open(self) -> bool:
        return bool(self.analytics_host)


@lru_cache
def get_settings() -> MonitoringSettings:
    return MonitoringSettings()
