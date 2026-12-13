"""报表平台的启动参数（环境变量前缀 ATLAS_REPORT_）。

★ 取数上限、默认超时、拒绝的网段这类业务参数不在这里：它们是系统参数（ops/settings.py），
  运营人员在运营中心改，每次用时读。
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

__all__ = ["ReportSettings", "get_settings"]


def _repo_root() -> Path:
    here = Path(__file__).resolve()
    return next((p for p in here.parents if (p / "uv.lock").is_file()), here.parents[3])


_REPO_ENV = _repo_root() / ".env"


class ReportSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="ATLAS_REPORT_", env_file=_REPO_ENV, extra="ignore"
    )

    #: 元数据库：分析库连接、数据集、看板。分析库里的业务数据不复制进来
    database_url: str = "postgresql+asyncpg://atlas:atlas@localhost:5433/atlas_report"
    #: 取数结果缓存、查询合并、同时查询槽位、表结构缓存
    redis_url: str = "redis://localhost:6380/0"
    #: Redis 键的服务段：atlas:{redis_service}:t:{企业}:…（测试用别的值，不碰开发数据）
    redis_service: str = "report"
    cors_origins: list[str] = []

    # ── 用户中心（身份与权限）────────────────────────────────────────
    uc_base_url: str = "http://127.0.0.1:8030"
    #: 本应用在用户中心的编码：调开放接口时 X-Caller-App 写它
    uc_app_code: str = "report"
    #: 「报表数据集」数据编码：只有私有数据集登记成它的数据对象
    uc_data_code: str = "ReportDataset"
    #: 报表管理员的操作码
    manage_operation: str = "report:manage"
    #: 授权快照缓存多久：授权、收回最多这么久生效
    authz_ttl_s: float = 30.0
    uc_timeout_s: float = 10.0

    # ── KMS：分析库的密码只以密文存 ─────────────────────────────────
    kms_url: str = "http://atlas-kms.atlas-system.svc.cluster.local:8110"
    #: KMS 里的密钥编码（调用方 report：加密、解密、换新）
    kms_key: str = "report.connection-password"

    #: 看板时间筛选「今年」「近 12 个月」按哪个时区算
    timezone: str = "Asia/Shanghai"
    #: 表结构核对任务多久跑一轮（秒）；0 = 不跑（测试）
    schema_check_every_s: float = 600.0

    #: 运营接口（/ops/v1）的签名密钥，和运营中心里登记本服务时的一致。空 = 没启用（一律 403）
    ops_api_key: SecretStr | None = None


@lru_cache
def get_settings() -> ReportSettings:
    return ReportSettings()
