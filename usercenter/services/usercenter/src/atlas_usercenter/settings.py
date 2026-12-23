"""用户中心的设置，分三类（atlas_appconfig/live.py）：

部署配置   运维管的、和安全有关的：连自己的库及连接池、进程数、HTTPS（Cookie Secure）、签名私钥和
           另外发布的公钥、运营接口的密钥、API 网关上的前缀。来自配置文件 / K8s Secret
代码里定的 访问令牌的 iss / aud：API 网关按它们验签，两边一起改
系统参数   其余（param 字段）：密码规则、登录锁定、令牌有效期……值在应用配置里，运营中心「系统参数」
           改，几秒内生效。★ 不从环境变量读

★ 安全策略模块本期不做（总体设计 §02）：密码与登录保护先作为系统参数在运营中心改，
  以后由安全策略模块提供配置界面接管。
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from atlas_appconfig import AppSettings, code_default, param
from pydantic import Field
from pydantic_settings import SettingsConfigDict

__all__ = ["UCSettings", "get_settings"]


def _repo_root() -> Path:
    """仓库根：往上第一个有 uv.lock 的目录 —— 目录层级调整后不用改。
    装进镜像（site-packages）后找不到，退回原来的 parents[3]，行为不变。"""
    here = Path(__file__).resolve()
    return next((p for p in here.parents if (p / "uv.lock").is_file()), here.parents[3])


_REPO_ENV = _repo_root() / ".env"


class UCSettings(AppSettings):
    config_name = "usercenter"
    model_config = SettingsConfigDict(env_prefix="ATLAS_UC_", env_file=_REPO_ENV, extra="ignore")

    # ══════════════════════════════════════════ 部署配置

    #: 用户中心库：与运行时、配置服务同一个 PG 实例上的**另一个 database**。
    #: ★ 用 localhost 而不是 127.0.0.1（同 atlas_skill 的说明：避开本机 brew 起的 PG）。
    database_url: str = "postgresql+asyncpg://atlas:atlas@localhost:5433/atlas_usercenter"
    #: 每个进程的数据库连接池：常驻 db_pool_size 个，忙时再多开 db_max_overflow 个；都占满时新请求
    #: 最多等 db_pool_timeout_s，等不到回 503。各服务的池加起来要小于 PostgreSQL 的 max_connections
    db_pool_size: int = 10
    db_max_overflow: int = 20
    db_pool_timeout_s: float = 30.0
    #: HTTP 进程数。★ 大于 1 时必须配 jwt_signing_key：没配时每个进程各生成一把签名私钥，互相不认
    workers: int = 1
    #: 管理台前端（dev 时 Next 经 rewrites 代理同源访问，CORS 只给直连调试用）
    cors_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:3100", "http://127.0.0.1:3100"]
    )
    #: 生产必须 True（HTTPS）；本机 http 开发为 False
    cookie_secure: bool = False

    # ── 登录令牌（c4-model/apigateway/code-auth.html）────────────────────────
    #: 签名私钥（PKCS#8 PEM，Ed25519；部署 Secret）。空 = 每个进程临时生成一把：只适合单副本开发，
    #: 重启后旧的访问令牌全部失效（前端会自动刷新）
    jwt_signing_key: str = ""
    #: 另外发布的公钥（JSON：{"kid": "公钥 PEM"}）。
    #: 换钥：先把新公钥放这里、过 5 分钟（网关刷新周期）
    #: 再换签名私钥，旧公钥挪到这里、再过 15 分钟删掉
    jwt_published_keys: str = ""
    #: 用户中心接口的外部前缀（经网关是 /uc）：刷新令牌的 Cookie 只发给 <前缀>/api/v1/auth
    cookie_path_prefix: str = "/uc"

    # ── 运营接口（/ops/v1，只给运营中心）─────────────────────────────
    #: 运营中心给本系统签名用的运营密钥（部署 Secret）。空 = 运营接口没启用，一律 403
    ops_api_key: str = ""

    # ══════════════════════════════════════════ 代码里定的（不从环境变量读）

    #: 访问令牌的 iss / aud：API 网关按它们验签
    jwt_issuer: str = code_default("atlas-usercenter")
    jwt_audience: str = code_default("atlas-gateway")

    # ══════════════════════════════════════════ 系统参数（应用配置）

    # ── 密码与登录保护（见模块说明）
    password_min_len: int = param(
        8, name="password.min_length", ge=6, le=128, description="密码至少几位"
    )
    password_need_upper: bool = param(
        True, name="password.need_upper", description="密码要不要有大写字母"
    )
    password_need_digit: bool = param(
        True, name="password.need_digit", description="密码要不要有数字"
    )
    password_need_symbol: bool = param(
        False, name="password.need_symbol", description="密码要不要有符号"
    )
    password_expire_days: int = param(
        90,
        name="password.expire_days",
        ge=0,
        description="密码多少天必须改一次（登录时提示改密）。0 = 不过期",
    )
    temp_password_days: int = param(
        7,
        name="password.temp_days",
        ge=1,
        description="管理员重置、新建账号发的临时密码几天内有效",
    )
    lock_after_failures: int = param(
        5, name="login.lock_after_failures", ge=1, description="连续输错几次密码锁定账号"
    )
    lock_minutes: int = param(15, name="login.lock_minutes", ge=1, description="锁定多少分钟")
    verify_cache_ttl_s: float = param(
        5.0,
        name="login.verify_cache_ttl_s",
        ge=0,
        description=(
            "网关校验（/api/v1/auth/verify，旧网关 auth_request 用）的进程内缓存（秒）："
            "登出、停用最多滞后这么久"
        ),
    )

    # ── 登录令牌（c4-model/apigateway/code-auth.html）
    access_minutes: int = param(
        15,
        name="token.access_minutes",
        ge=1,
        description=(
            "访问令牌（JWT，网关本地验签）的有效期（分钟）：登出、停用在网关最多滞后这么久"
            "（下游取授权快照时已拒绝）"
        ),
    )
    refresh_days: int = param(
        14,
        name="token.refresh_days",
        ge=1,
        description="刷新令牌从登录起算的绝对期限（天），轮换不续期：到期要重新登录",
    )
    refresh_grace_s: int = param(
        30,
        name="token.refresh_grace_s",
        ge=0,
        description=(
            "刷新令牌轮换后，旧的还能用多久（秒；两个标签页同时刷新、弱网重传）。"
            "过了这段再用算被盗，整个会话作废"
        ),
    )

    # ── 开放接口
    app_token_hours: int = param(
        2, name="open.app_token_hours", ge=1, description="应用令牌（开放接口）的有效期（小时）"
    )


@lru_cache
def get_settings() -> UCSettings:
    return UCSettings()
