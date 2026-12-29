from __future__ import annotations

from functools import lru_cache

from atlas_appconfig import param
from atlas_servicekit import ServiceSettings
from pydantic import Field
from pydantic_settings import SettingsConfigDict

from .i18n import t

__all__ = ["OpsSettings", "get_settings"]


def _address(code: str, name: str, port: int | None) -> str:
    said = (
        t("param.optionalSystemUrl", name=name) if port is None else t("param.systemUrl", name=name)
    )
    return param(
        "" if port is None else f"http://127.0.0.1:{port}",
        name=f"systems.{code}.base_url",
        description=said,
    )


class OpsSettings(ServiceSettings):
    config_name = "opscenter"
    model_config = SettingsConfigDict(env_prefix="ATLAS_OPS_")

    database_url: str = "postgresql+asyncpg://atlas:atlas@localhost:5433/atlas_opscenter"
    cors_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:3300", "http://127.0.0.1:3300"]
    )
    #: JSON：{系统编码: 运营密钥}（部署 Secret）。没有密钥的系统一律调不通（对方也会 403）；
    #: opscenter 这一项是运营中心自己的系统参数接口用的
    system_keys: dict[str, str] = Field(default_factory=dict)
    #: ★ 不叫 ATLAS_OPS_PORT：K8s Service 会注入同名遗留变量（同用户中心的坑）
    http_port: int = 8100

    usercenter_url: str = _address("usercenter", t("system.usercenter"), 8030)
    atlas_url: str = _address("atlas", "Atlas", 8000)
    knowledge_url: str = _address("knowledge", t("system.knowledge"), 8050)
    skill_url: str = _address("skill", t("system.skill"), 8020)
    mcpgateway_url: str = _address("mcpgateway", t("system.mcpgateway"), 8070)
    modelgateway_url: str = _address("modelgateway", t("system.modelgateway"), 8090)
    memory_url: str = _address("memory", t("system.memory"), 8060)
    teamflow_url: str = _address("teamflow", "AI TeamFlow", 8040)
    coderepo_url: str = _address("coderepo", t("system.coderepo"), 8120)
    report_url: str = _address("report", t("system.report"), 8130)
    message_url: str = _address("message", t("system.message"), 8170)
    wiki_url: str = _address("wiki", "Wiki", 8180)
    dataplatform_url: str = _address("dataplatform", t("system.dataplatform"), None)
    devicegw_url: str = _address("devicegw", t("system.devicegw"), 8095)
    kms_url: str = _address("kms", t("system.kms"), 8110)
    monitoring_url: str = _address("monitoring", t("system.monitoring"), None)
    logquery_url: str = _address("logquery", t("system.logquery"), None)

    call_timeout_s: float = param(
        60.0,
        name="call.timeout_s",
        restart=True,
        gt=0,
        description=t("param.callTimeout"),
    )
    authz_cache_s: float = param(
        30.0,
        name="authz.cache_s",
        restart=True,
        ge=0,
        description=t("param.accessTtl"),
    )
    home_url: str = param(
        "/opscenter-ui/",
        name="catalog.home_url",
        restart=True,
        description=t("param.homeUrl"),
    )
    catalog_sync_s: float = param(
        300.0,
        name="catalog.sync_s",
        restart=True,
        gt=0,
        description=t("param.catalogInterval"),
    )
    signup_timezone: str = param(
        "Asia/Shanghai",
        name="signup.timezone",
        description=t("param.signupTimezone"),
    )
    sweep_interval_s: float = param(
        5.0,
        name="sweep.interval_s",
        restart=True,
        gt=0,
        description=t("param.operationInterval"),
    )
    lease_s: float = param(
        120.0,
        name="sweep.lease_s",
        restart=True,
        gt=0,
        description=t("param.operationLease"),
    )
    signup_sweep_s: float = param(
        3600.0,
        name="signup.sweep_s",
        restart=True,
        gt=0,
        description=t("param.signupSweepInterval"),
    )

    def url_of(self, code: str) -> str:
        if code == "opscenter":
            return f"http://127.0.0.1:{self.http_port}"
        return str(getattr(self, f"{code}_url"))


@lru_cache
def get_settings() -> OpsSettings:
    return OpsSettings()
