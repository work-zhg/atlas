from __future__ import annotations

from datetime import time
from functools import lru_cache
from typing import Annotated
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from atlas_appconfig import code_default, param
from atlas_servicekit import ServiceSettings
from pydantic import AfterValidator, SecretStr
from pydantic_settings import SettingsConfigDict

__all__ = ["PlatformSettings", "get_settings"]


def _known_timezone(value: str) -> str:
    try:
        ZoneInfo(value)
    except ZoneInfoNotFoundError as exc:
        raise ValueError(f"未知的时区：{value}") from exc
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

    #: 调 KMS 时的调用方编码
    kms_caller: str = code_default("dataplatform")
    #: 业务库只读账号、分析库平台账号的密码（deploy/local/kms-keys.json 建）
    kms_key: str = code_default("dataplatform.account-password")
    #: 本平台在报表平台里的提供方编码
    provider_code: str = code_default("dataplatform")

    kms_url: str = param(
        "http://127.0.0.1:8110",
        name="kms.url",
        restart=True,
        description="KMS 的地址（只在集群内）",
    )
    report_url: str = param(
        "http://127.0.0.1:8130",
        name="report.base_url",
        restart=True,
        description="报表平台的地址，企业开通时登记发布库的只读连接",
    )

    warehouse_host: str = param(
        "127.0.0.1",
        name="warehouse.host",
        restart=True,
        description="StarRocks FE 节点地址，也用于登记到报表平台",
    )
    warehouse_port: int = param(
        9030, name="warehouse.query_port", restart=True, description="查询端口（MySQL 协议）"
    )
    warehouse_http_port: int = param(
        8030, name="warehouse.http_port", restart=True, description="导入端口（同步 Pod 写数据用）"
    )
    report_cores: int = param(
        0,
        name="warehouse.report_cores",
        ge=0,
        description="每个计算节点为报表预留的 CPU 核数，空闲时可供加工任务使用。"
        "必须小于计算节点的核数；0 表示不预留，按权重分配",
    )
    pipeline_cpu_percent: int = param(
        25,
        name="warehouse.pipeline_cpu_percent",
        ge=1,
        le=100,
        description="未预留核时，加工任务相对报表的 CPU 权重（%）"
        "，例如 25 表示报表与加工为 4:1；空闲资源可互相使用",
    )
    report_query_mem_mb: int = param(
        1024,
        name="warehouse.report_query_mem_mb",
        ge=64,
        description="单条报表查询在单个计算节点的内存上限（MB），超出后终止该查询",
    )
    report_query_cpu_s: int = param(
        100,
        name="warehouse.report_query_cpu_s",
        ge=1,
        description="单条报表查询的 CPU 时间上限（秒），超出后终止该查询",
    )
    reader_connections: int = param(
        20,
        name="outlet.max_connections",
        ge=1,
        description="每个企业只读账号的最大连接数",
    )

    timezone: Annotated[str, AfterValidator(_known_timezone)] = param(
        "Asia/Shanghai",
        name="schedule.timezone",
        restart=True,
        description="业务日期使用的时区（IANA 时区名），需与报表平台一致",
    )
    open_at: Annotated[str, AfterValidator(_clock)] = param(
        "02:00",
        name="schedule.open_at",
        restart=True,
        description="每日批次的创建时间（时:分），不能早于 01:00",
    )
    tick_every_s: float = param(
        5.0,
        name="schedule.tick_s",
        restart=True,
        gt=0,
        description="调度检查间隔（秒）",
    )

    worker_slots: int = param(
        4, name="worker.slots", restart=True, ge=1, description="单个执行器的并发任务数"
    )
    stall_after_s: int = param(
        1800,
        name="worker.stall_after_s",
        ge=60,
        description="任务无新增写入的最长时间（秒），超过后判定为卡住并重试",
    )
    sync_image: str = param(
        "atlas-seatunnel:2.3.13", name="sync.image", description="同步 Pod 的镜像（SeaTunnel）"
    )
    sync_namespace: str = param(
        "atlas-sync", name="sync.namespace", restart=True, description="同步 Pod 所在的命名空间"
    )
    sync_memory_mb: int = param(
        1024, name="sync.memory_mb", ge=512, description="单个同步 Pod 的内存上限（MB）"
    )


@lru_cache
def get_settings() -> PlatformSettings:
    return PlatformSettings()
