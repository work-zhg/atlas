from __future__ import annotations

from atlas_appconfig import AppSettings
from pydantic import BaseModel, ConfigDict, Field, SecretStr
from pydantic_settings import SettingsConfigDict

__all__ = ["AccountsSettings", "RedisGrant", "ServiceAccounts", "StorageGrant"]


class RedisGrant(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    keys: tuple[str, ...]
    channels: tuple[str, ...] = ()


class StorageGrant(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    write: tuple[str, ...]
    read: tuple[str, ...] = ()
    deny: tuple[str, ...] = ()
    browse: tuple[str, ...] = ()


class ServiceAccounts(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    database: str = Field(pattern=r"^[a-z][a-z0-9_]{0,40}$")
    connections: int = Field(default=60, ge=2)
    export: str | None = Field(default=None, pattern=r"^[a-z][a-z0-9_]{0,40}$")
    redis: RedisGrant | None = None
    storage: StorageGrant | None = None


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
    #: 对象存储（MinIO）的地址；不配就不管对象存储的账号
    storage_url: str | None = None
    #: 大家共用的桶
    storage_bucket: str = "atlas-dev"
    #: 对象存储的管理员
    storage_admin_user: SecretStr | None = None
    storage_admin_password: SecretStr | None = None
    #: 各服务的 Secret 写在哪个命名空间
    secret_namespace: str = "atlas-system"
    #: 不归这里管、但也不许服务账号连的库。★ PostgreSQL 里新建的库默认谁都能连
    closed_databases: tuple[str, ...] = ("postgres",)
    #: 服务 → 它的账号
    services: dict[str, ServiceAccounts] = Field(default_factory=dict)
    #: 不是我们的服务、但也要碰对象存储的。★ 不跟着每季度换口令：它们只在启动或挂载时读一次
    storage_clients: dict[str, StorageGrant] = Field(default_factory=dict)
