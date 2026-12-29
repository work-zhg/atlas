from __future__ import annotations

from functools import lru_cache
from typing import Literal

from atlas_appconfig import code_default, param
from atlas_servicekit import ServiceSettings
from pydantic import Field, SecretStr
from pydantic_settings import SettingsConfigDict

__all__ = ["WikiSettings", "get_settings"]


class WikiSettings(ServiceSettings):
    config_name = "wiki"
    model_config = SettingsConfigDict(env_prefix="ATLAS_WIKI_")

    http_port: int = 8180
    #: 独立库：项目、成员同步的进度、搜索用的词。文件和历史在 Git，级别在用户中心
    database_url: str = "postgresql+asyncpg://atlas:atlas@localhost:5433/atlas_wiki"
    #: 分布式锁（同一份内容只取一次）、转换的共用名额
    redis_url: str = "redis://localhost:6380/0"
    #: Redis 键的服务段：atlas:{redis_service}:t:{企业}:…（测试用别的值，不碰开发数据）
    redis_service: str = "wiki"
    #: 内容缓存（S3 兼容）：目录、文件、文字、转好的 PDF，按内容编号存，丢了能重做
    oss_endpoint: str = "http://localhost:9000"
    oss_bucket: str = "atlas-dev"
    oss_region: str = "us-east-1"
    oss_addressing_style: Literal["auto", "path", "virtual"] = "path"
    oss_access_key_id: SecretStr | None = None
    oss_access_key_secret: SecretStr | None = None
    cors_origins: list[str] = Field(default_factory=list)
    #: 运营接口（/ops/v1）的签名密钥，和运营中心里登记本服务时的一致。空 = 没启用（一律 403）
    ops_api_key: SecretStr | None = None

    #: 「Wiki 项目」数据编码：数据 id = 项目编号
    uc_data_code: str = code_default("WikiProject")
    #: 「新建 Wiki 项目」的操作码
    create_operation: str = code_default("wiki:project:create")

    uc_base_url: str = param(
        "http://127.0.0.1:8030",
        name="uc.base_url",
        restart=True,
        description="用户中心的地址（授权快照、项目的数据权限、成员名单）",
    )
    uc_app_code: str = param(
        "wiki",
        name="uc.app_code",
        restart=True,
        description="本应用在用户中心、代码仓库里的编码：调它们的接口时 X-Caller-App 写它",
    )
    uc_timeout_s: float = param(
        10.0, name="uc.timeout_s", restart=True, gt=0, description="调用户中心的超时（秒）"
    )
    authz_ttl_s: float = param(
        30.0,
        name="uc.authz_ttl_s",
        restart=True,
        ge=0,
        description="查看用的级别缓存多久（秒）：收回只读权限最多这么久生效。修改每次当场问",
    )

    coderepo_url: str = param(
        "http://127.0.0.1:8120",
        name="coderepo.url",
        restart=True,
        description="代码仓库服务的地址（只在集群内）：建仓库、读写文件、设成员",
    )
    coderepo_timeout_s: float = param(
        60.0,
        name="coderepo.timeout_s",
        restart=True,
        gt=0,
        description="调代码仓库服务的超时（秒）；读大文件时是两段数据之间的间隔",
    )
    coderepo_caller: str = param(
        "coderepo",
        name="internal.coderepo_caller",
        restart=True,
        description="推送通知的内部接口只收这个调用方（X-Caller-App）",
    )

    converter_url: str = param(
        "",
        name="preview.converter_url",
        restart=True,
        description="文档转换组件 Gotenberg 的地址：把 Word、PPT 转成 PDF。空 = 没有，不能预览",
    )

    mail_domain: str = param(
        "users.atlas.internal",
        name="commit.mail_domain",
        restart=True,
        description="提交记录里作者邮箱的域名：用平台内部的地址，不用真实邮箱",
    )

    def oss_login(self) -> tuple[str, str] | None:
        return self.login_pair("oss_access_key_id", "oss_access_key_secret")


@lru_cache
def get_settings() -> WikiSettings:
    return WikiSettings()
