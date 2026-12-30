from __future__ import annotations

from datetime import time
from functools import lru_cache
from typing import Annotated
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from atlas_appconfig import code_default, param
from atlas_servicekit import ServiceSettings
from pydantic import AfterValidator, SecretStr
from pydantic_settings import SettingsConfigDict

from .i18n import t

__all__ = ["PlatformSettings", "get_settings"]


def _known_timezone(value: str) -> str:
    try:
        ZoneInfo(value)
    except ZoneInfoNotFoundError as exc:
        raise ValueError(t("params.unknownTimezone", value=value)) from exc
    return value


def _clock(value: str) -> str:
    time.fromisoformat(value)
    return value


class PlatformSettings(ServiceSettings):
    config_name = "dataplatform"
    model_config = SettingsConfigDict(env_prefix="ATLAS_DATAPLATFORM_")

    http_port: int = 8140

    #: 元数据库：目录、批次、运行、发布记录、企业发布库的登记
    database_url: str = "postgresql+asyncpg://atlas:atlas@localhost:5433/atlas_dataplatform"
    #: 运营接口（/ops/v1）的签名密钥，和运营中心里登记本服务时的一致。空 = 没启用（一律 403）
    ops_api_key: SecretStr | None = None
    #: 往报表平台登记连接的签名密钥：只能登记、撤销，和运营接口的不是同一把
    reader_key: SecretStr | None = None
    #: 往监控告警登记告警账号、推指标目录的签名密钥，和上面那把不是同一把
    alert_key: SecretStr | None = None

    #: 调 KMS 时的调用方编码
    kms_caller: str = code_default("dataplatform")
    #: 业务库只读账号、分析库平台账号的密码（deploy/local/kms-keys.json 建）
    kms_key: str = code_default("dataplatform.account-password")
    #: 本平台在报表平台、监控告警里的提供方编码
    provider_code: str = code_default("dataplatform")

    kms_url: str = param(
        "http://127.0.0.1:8110",
        name="kms.url",
        restart=True,
        description=t("params.kmsUrl"),
    )
    report_url: str = param(
        "http://127.0.0.1:8130",
        name="report.base_url",
        restart=True,
        description=t("params.reportUrl"),
    )
    monitoring_url: str = param(
        "",
        name="monitoring.base_url",
        restart=True,
        description=t("params.monitoringUrl"),
    )

    warehouse_host: str = param(
        "127.0.0.1",
        name="warehouse.host",
        restart=True,
        description=t("params.warehouseHost"),
    )
    warehouse_port: int = param(
        9030, name="warehouse.query_port", restart=True, description=t("params.queryPort")
    )
    warehouse_http_port: int = param(
        8030, name="warehouse.http_port", restart=True, description=t("params.httpPort")
    )
    report_cores: int = param(
        0,
        name="warehouse.report_cores",
        ge=0,
        description=t("params.reservedCores"),
    )
    pipeline_cpu_percent: int = param(
        25,
        name="warehouse.pipeline_cpu_percent",
        ge=1,
        le=100,
        description=t("params.transformWeight"),
    )
    alert_cpu_percent: int = param(
        10,
        name="warehouse.alert_cpu_percent",
        ge=1,
        le=100,
        description=t("params.alertWeight"),
    )
    report_query_mem_mb: int = param(
        1024,
        name="warehouse.report_query_mem_mb",
        ge=64,
        description=t("params.queryMemory"),
    )
    report_query_cpu_s: int = param(
        100,
        name="warehouse.report_query_cpu_s",
        ge=1,
        description=t("params.queryCpu"),
    )
    reader_connections: int = param(
        20,
        name="outlet.max_connections",
        ge=1,
        description=t("params.readerConnections"),
    )
    alert_connections: int = param(
        5,
        name="outlet.alert_max_connections",
        ge=1,
        description=t("params.alertConnections"),
    )

    timezone: Annotated[str, AfterValidator(_known_timezone)] = param(
        "Asia/Shanghai",
        name="schedule.timezone",
        restart=True,
        description=t("params.timezone"),
    )
    open_at: Annotated[str, AfterValidator(_clock)] = param(
        "02:00",
        name="schedule.open_at",
        restart=True,
        description=t("params.openAt"),
    )
    tick_every_s: float = param(
        5.0,
        name="schedule.tick_s",
        restart=True,
        gt=0,
        description=t("params.tickSeconds"),
    )

    worker_slots: int = param(
        4, name="worker.slots", restart=True, ge=1, description=t("params.workerSlots")
    )
    stall_after_s: int = param(
        1800,
        name="worker.stall_after_s",
        ge=60,
        description=t("params.stallSeconds"),
    )
    sync_image: str = param(
        "atlas-seatunnel:2.3.13", name="sync.image", description=t("params.syncImage")
    )
    sync_namespace: str = param(
        "atlas-sync", name="sync.namespace", restart=True, description=t("params.syncNamespace")
    )
    sync_memory_mb: int = param(
        1024, name="sync.memory_mb", ge=512, description=t("params.syncMemory")
    )


@lru_cache
def get_settings() -> PlatformSettings:
    return PlatformSettings()
