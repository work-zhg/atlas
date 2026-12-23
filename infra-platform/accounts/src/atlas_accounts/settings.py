"""账号清单。集群里是 deploy/local/config/accounts.yaml，加一个服务就加一行。"""

from __future__ import annotations

from atlas_appconfig import AppSettings
from pydantic import BaseModel, ConfigDict, Field, SecretStr
from pydantic_settings import SettingsConfigDict

__all__ = ["AccountsSettings", "RedisGrant", "ServiceAccounts"]


class RedisGrant(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    #: 能碰哪些键（Redis 的通配写法）。新的键一律 atlas:<服务>: 开头
    keys: tuple[str, ...]
    #: 能收发哪些频道
    channels: tuple[str, ...] = ()


class ServiceAccounts(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    #: 它的库。没有就建
    database: str = Field(pattern=r"^[a-z][a-z0-9_]{0,40}$")
    #: 每个运行账号最多同时几个连接：（连接池 + 忙时多开）× 副本，再留滚动更新时新旧并存的份
    connections: int = Field(default=60, ge=2)
    #: 有导出视图给数据平台读：抽数账号的名字
    export: str | None = Field(default=None, pattern=r"^[a-z][a-z0-9_]{0,40}$")
    redis: RedisGrant | None = None


class AccountsSettings(AppSettings):
    config_name = "accounts"
    model_config = SettingsConfigDict(env_prefix="ATLAS_ACCOUNTS_", extra="ignore")

    #: PostgreSQL 的地址，带管理员账号的名字（不带口令），库随便指一个
    database_url: str = "postgresql://atlas@localhost:5433/postgres"
    #: 管理员口令
    database_admin_password: SecretStr | None = None
    #: 还没换成上面那个口令时（刚装好）用的
    database_initial_password: SecretStr = SecretStr("atlas")
    #: Redis 的地址，不带库号
    redis_url: str = "redis://localhost:6380"
    #: Redis 管理员（atlas-admin）的口令，第一次跑时按它建
    redis_admin_password: SecretStr | None = None
    #: 各服务的 Secret 写在哪个命名空间
    secret_namespace: str = "atlas-system"
    #: 不归这里管、但也不许服务账号连的库。★ PostgreSQL 里新建的库默认谁都能连
    closed_databases: tuple[str, ...] = ("postgres",)
    #: 服务 → 它的账号
    services: dict[str, ServiceAccounts] = Field(default_factory=dict)
