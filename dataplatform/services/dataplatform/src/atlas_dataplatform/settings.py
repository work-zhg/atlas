"""数据平台的设置（环境变量前缀 ATLAS_DATAPLATFORM_），分三类（atlas_appconfig/live.py）：

部署配置   自己的元数据库、两把签名密钥。来自配置文件 / K8s Secret
代码里定的 在 KMS、报表平台登记的编码
系统参数   其余（param 字段）：分析库和报表平台的地址、几点开批次、同步 Pod 的镜像和内存……
           值在应用配置里，运营中心「系统参数」改。★ 不从环境变量读；部署时的初始值见
           deploy/local/params/dataplatform.json

★ 分析库三个平台账号的密码不在这里：bootstrap 时生成，KMS 加密存在 dp_warehouse_account。
"""

from __future__ import annotations

from datetime import time
from functools import lru_cache
from pathlib import Path
from typing import Annotated
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from atlas_appconfig import AppSettings, code_default, param
from pydantic import AfterValidator, SecretStr
from pydantic_settings import SettingsConfigDict

__all__ = ["PlatformSettings", "get_settings"]


def _repo_root() -> Path:
    here = Path(__file__).resolve()
    return next((p for p in here.parents if (p / "uv.lock").is_file()), here.parents[3])


def _known_timezone(value: str) -> str:
    # 保存时就报错：写错的时区名不该等到凌晨开批次时才失败
    try:
        ZoneInfo(value)
    except ZoneInfoNotFoundError as exc:  # 它是 KeyError，pydantic 只收 ValueError
        raise ValueError(f"未知的时区：{value}") from exc
    return value


def _clock(value: str) -> str:
    time.fromisoformat(value)  # 写错时抛 ValueError
    return value


class PlatformSettings(AppSettings):
    config_name = "dataplatform"
    model_config = SettingsConfigDict(
        env_prefix="ATLAS_DATAPLATFORM_", env_file=_repo_root() / ".env", extra="ignore"
    )

    # ══════════════════════════════════════════ 部署配置

    #: 元数据库：目录、批次、运行、发布记录、企业发布库的登记
    database_url: str = "postgresql+asyncpg://atlas:atlas@localhost:5433/atlas_dataplatform"
    #: 运营接口（/ops/v1）的签名密钥，和运营中心里登记本服务时的一致。空 = 没启用（一律 403）
    ops_api_key: SecretStr | None = None
    #: 往报表平台登记连接的签名密钥：只能登记、撤销，和运营接口的不是同一把
    reader_key: SecretStr | None = None

    # ══════════════════════════════════════════ 代码里定的（不从环境变量读）

    #: 调 KMS 时的调用方编码
    kms_caller: str = code_default("dataplatform")
    #: 业务库只读账号、分析库平台账号的密码（deploy/local/kms-keys.json 建）
    kms_key: str = code_default("dataplatform.account-password")
    #: 本平台在报表平台里的提供方编码
    provider_code: str = code_default("dataplatform")

    # ══════════════════════════════════════════ 系统参数（应用配置）

    kms_url: str = param(
        "http://atlas-kms.atlas-system.svc.cluster.local:8110",
        name="kms.url",
        restart=True,
        description="KMS 的地址（只在集群内）",
    )
    report_url: str = param(
        "http://atlas-report.atlas-system.svc.cluster.local:8130",
        name="report.base_url",
        restart=True,
        description="报表平台的地址：企业开通时把发布库的只读连接登记过去",
    )

    # ── 分析库
    warehouse_host: str = param(
        "atlas-starrocks-fe.atlas-warehouse.svc.cluster.local",
        name="warehouse.host",
        restart=True,
        description="StarRocks 入口节点的地址；也是登记给报表平台的地址",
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
        description="每个计算节点给报表留几个专用的核：加工再重也占不走，报表闲着时借给加工。"
        "要比计算节点的核数少至少一个（8 核的机器可以留 4 个）；0 = 不专用，按权重分",
    )
    pipeline_cpu_percent: int = param(
        25,
        name="warehouse.pipeline_cpu_percent",
        ge=1,
        le=100,
        description="没有专用的核时，加工的算力权重是报表的百分之几：两边都忙时按它分"
        "（25 = 报表 4 份、加工 1 份），一边闲着时另一边可以全用",
    )
    report_query_mem_mb: int = param(
        1024,
        name="warehouse.report_query_mem_mb",
        ge=64,
        description="一条报表查询在一个计算节点上最多用多少内存（MB），超了只停这一条",
    )
    report_query_cpu_s: int = param(
        100,
        name="warehouse.report_query_cpu_s",
        ge=1,
        description="一条报表查询最多用多少 CPU 时间（秒），超了只停这一条",
    )
    reader_connections: int = param(
        20,
        name="outlet.max_connections",
        ge=1,
        description="每个企业的只读账号同时最多几个连接",
    )

    # ── 调度
    timezone: Annotated[str, AfterValidator(_known_timezone)] = param(
        "Asia/Shanghai",
        name="schedule.timezone",
        restart=True,
        description="「哪一天」按哪个时区算（IANA 时区名），要和报表平台的一致",
    )
    open_at: Annotated[str, AfterValidator(_clock)] = param(
        "02:00",
        name="schedule.open_at",
        restart=True,
        description="每天几点开前一天的批次（时:分）。不要早于 01:00：跨零点的调用要等它写完",
    )
    tick_every_s: float = param(
        5.0,
        name="schedule.tick_s",
        restart=True,
        gt=0,
        description="多久看一次有没有该开的批次、等齐了的任务（秒）",
    )

    # ── 执行
    worker_slots: int = param(
        4, name="worker.slots", restart=True, ge=1, description="一个执行器同时带几条任务"
    )
    stall_after_s: int = param(
        1800,
        name="worker.stall_after_s",
        ge=60,
        description="一条任务多久没有新写入的行就判为卡住、停掉重来（秒）。行数还在涨就不停它",
    )
    sync_image: str = param(
        "atlas-seatunnel:2.3.13", name="sync.image", description="同步 Pod 的镜像（SeaTunnel）"
    )
    sync_namespace: str = param(
        "atlas-sync", name="sync.namespace", restart=True, description="同步 Pod 起在哪个命名空间"
    )
    sync_memory_mb: int = param(
        1024, name="sync.memory_mb", ge=512, description="一个同步 Pod 的内存上限（MB）"
    )


@lru_cache
def get_settings() -> PlatformSettings:
    return PlatformSettings()
