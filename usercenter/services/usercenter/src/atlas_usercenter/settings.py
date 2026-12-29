from __future__ import annotations

from functools import lru_cache
from typing import Annotated

from atlas_appconfig import code_default, param
from atlas_base import LOCALES, SOURCE_LOCALE
from atlas_servicekit import ServiceSettings
from pydantic import AfterValidator, Field
from pydantic_settings import SettingsConfigDict

from .i18n import t

__all__ = ["UCSettings", "get_settings"]


def _known_locales(value: list[str]) -> list[str]:
    unknown = [code for code in value if code not in LOCALES]
    if unknown:
        raise ValueError(t("language.unknown", unknown=list(unknown)))
    if SOURCE_LOCALE not in value:
        raise ValueError(t("language.cannotRemove", source_locale=SOURCE_LOCALE))
    return [code for code in LOCALES if code in value]


class UCSettings(ServiceSettings):
    config_name = "usercenter"
    model_config = SettingsConfigDict(env_prefix="ATLAS_UC_")

    http_port: int = 8030

    #: 用户中心库：与运行时、配置服务同一个 PG 实例上的**另一个 database**。
    #: ★ 用 localhost 而不是 127.0.0.1（同 atlas_skill 的说明：避开本机 brew 起的 PG）。
    database_url: str = "postgresql+asyncpg://atlas:atlas@localhost:5433/atlas_usercenter"
    #: 每个进程的数据库连接池：常驻 db_pool_size 个，忙时再多开 db_max_overflow 个；都占满时新请求
    #: 最多等 db_pool_timeout_s，等不到回 503。各服务的池加起来要小于 PostgreSQL 的 max_connections
    db_pool_size: int = 10
    db_max_overflow: int = 20
    db_pool_timeout_s: float = 30.0
    #: 管理台前端（dev 时 Next 经 rewrites 代理同源访问，CORS 只给直连调试用）
    cors_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:3100", "http://127.0.0.1:3100"]
    )
    #: 生产必须 True（HTTPS）；本机 http 开发为 False
    cookie_secure: bool = False

    #: 签名私钥（PKCS#8 PEM，Ed25519；部署 Secret）。空 = 每个进程临时生成一把：只适合单副本开发，
    #: 重启后旧的访问令牌全部失效（前端会自动刷新）
    jwt_signing_key: str = ""
    #: 另外发布的公钥（JSON：{"kid": "公钥 PEM"}）。
    #: 换钥：先把新公钥放这里、过 5 分钟（网关刷新周期）
    #: 再换签名私钥，旧公钥挪到这里、再过 15 分钟删掉
    jwt_published_keys: str = ""
    #: 用户中心接口的外部前缀（经网关是 /uc）：刷新令牌的 Cookie 只发给 <前缀>/api/v1/auth
    cookie_path_prefix: str = "/uc"

    #: 运营中心给本系统签名用的运营密钥（部署 Secret）。空 = 运营接口没启用，一律 403
    ops_api_key: str = ""

    #: 访问令牌的 iss / aud：API 网关按它们验签
    jwt_issuer: str = code_default("atlas-usercenter")
    jwt_audience: str = code_default("atlas-gateway")

    password_min_len: int = param(
        8, name="password.min_length", ge=6, le=128, description=t("param.passwordMinLength")
    )
    password_need_upper: bool = param(
        True, name="password.need_upper", description=t("param.passwordNeedUpper")
    )
    password_need_digit: bool = param(
        True, name="password.need_digit", description=t("param.passwordNeedDigit")
    )
    password_need_symbol: bool = param(
        False, name="password.need_symbol", description=t("param.passwordNeedSymbol")
    )
    password_expire_days: int = param(
        90,
        name="password.expire_days",
        ge=0,
        description=t("param.passwordExpireDays"),
    )
    temp_password_days: int = param(
        7,
        name="password.temp_days",
        ge=1,
        description=t("param.tempPasswordDays"),
    )
    lock_after_failures: int = param(
        5, name="login.lock_after_failures", ge=1, description=t("param.lockAfterFailures")
    )
    lock_minutes: int = param(
        15, name="login.lock_minutes", ge=1, description=t("param.lockMinutes")
    )

    open_locales: Annotated[list[str], AfterValidator(_known_locales)] = param(
        [SOURCE_LOCALE],
        name="language.open",
        description=(t("param.openLocales")),
    )
    phone_apps: list[str] = param(
        ["message"],
        name="open.phone_apps",
        description=(t("param.phoneApps")),
    )

    coderepo_url: str = param(
        "",
        name="coderepo.url",
        description=(t("param.coderepoUrl")),
    )

    access_minutes: int = param(
        15,
        name="token.access_minutes",
        ge=1,
        description=(t("param.accessMinutes")),
    )
    refresh_days: int = param(
        14,
        name="token.refresh_days",
        ge=1,
        description=t("param.refreshDays"),
    )
    refresh_grace_s: int = param(
        30,
        name="token.refresh_grace_s",
        ge=0,
        description=(t("param.refreshGrace")),
    )


@lru_cache
def get_settings() -> UCSettings:
    return UCSettings()
