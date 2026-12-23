"""运营中心的设置（环境变量前缀 ATLAS_OPS_），分两类（atlas_appconfig/live.py）：

部署配置   运维管的、和安全有关的：连自己的库、各系统的运营密钥（Secret，和各系统自己的 ops_api_key
           一致）、CORS、端口
系统参数   其余（param 字段）：各系统的地址、调用超时、同步间隔……值在应用配置里，运营中心「系统参数
           › 运营中心」改。★ 不从环境变量读；部署时的初始值见 deploy/local/params/opscenter.json

★ 有哪些系统、声明了哪几组能力、模块、开通顺序在代码里（systems.py），这里只有地址。
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from atlas_appconfig import AppSettings, param
from pydantic import Field
from pydantic_settings import SettingsConfigDict

__all__ = ["OpsSettings", "get_settings"]


def _repo_root() -> Path:
    here = Path(__file__).resolve()
    return next((p for p in here.parents if (p / "uv.lock").is_file()), here.parents[3])


_REPO_ENV = _repo_root() / ".env"


def _address(code: str, name: str, port: int | None) -> str:
    """一个系统的地址：本机开发的默认是宿主上的默认端口，集群里的在部署初始值里。
    port=None：可以不部署的系统，默认留空。"""
    # 英文名和中文挨着要空一格（「调 Atlas 的」），中文名不用
    head = f"{name} " if name[-1].isascii() else name
    mid = f" {head}" if name[0].isascii() else head
    note = "。没有部署就留空" if port is None else ""
    return param(
        "" if port is None else f"http://127.0.0.1:{port}",
        name=f"systems.{code}.base_url",
        description=f"{head}的内部地址：运营中心经它调{mid}的运营接口（/ops/v1）。"
        f"改了几秒后生效{note}",
    )


class OpsSettings(AppSettings):
    config_name = "opscenter"
    model_config = SettingsConfigDict(env_prefix="ATLAS_OPS_", env_file=_REPO_ENV, extra="ignore")

    # ══════════════════════════════════════════ 部署配置

    database_url: str = "postgresql+asyncpg://atlas:atlas@localhost:5433/atlas_opscenter"
    cors_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:3300", "http://127.0.0.1:3300"]
    )
    #: JSON：{系统编码: 运营密钥}（部署 Secret）。没有密钥的系统一律调不通（对方也会 403）；
    #: opscenter 这一项是运营中心自己的系统参数接口用的
    system_keys: dict[str, str] = Field(default_factory=dict)
    #: ★ 不叫 ATLAS_OPS_PORT：K8s Service 会注入同名遗留变量（同用户中心的坑）
    http_port: int = 8100

    # ══════════════════════════════════════════ 系统参数：各系统的地址（systems.py 里登记的）

    usercenter_url: str = _address("usercenter", "用户中心", 8030)
    atlas_url: str = _address("atlas", "Atlas", 8000)
    knowledge_url: str = _address("knowledge", "知识库", 8050)
    skill_url: str = _address("skill", "技能", 8020)
    mcpgateway_url: str = _address("mcpgateway", "MCP 网关", 8070)
    modelgateway_url: str = _address("modelgateway", "模型平台", 8090)
    memory_url: str = _address("memory", "记忆服务", 8060)
    teamflow_url: str = _address("teamflow", "AI TeamFlow", 8040)
    coderepo_url: str = _address("coderepo", "代码仓库", 8120)
    report_url: str = _address("report", "报表平台", 8130)
    dataplatform_url: str = _address("dataplatform", "数据平台", None)
    devicegw_url: str = _address("devicegw", "设备网关", 8095)

    # ══════════════════════════════════════════ 系统参数：其余

    call_timeout_s: float = param(
        60.0,
        name="call.timeout_s",
        restart=True,
        gt=0,
        description="调各系统运营接口的超时（秒）。删除一批数据可能要一会儿",
    )
    authz_cache_s: float = param(
        30.0,
        name="authz.cache_s",
        restart=True,
        ge=0,
        description="用户中心的授权快照、各模块级别缓存多久（秒）：收回授权、停用账号最长这么久生效",
    )
    home_url: str = param(
        "/opscenter-ui/",
        name="catalog.home_url",
        restart=True,
        description="「应用切换」「我的应用」点开运营中心去的地址（同步进用户中心的应用目录）",
    )
    catalog_sync_s: float = param(
        300.0,
        name="catalog.sync_s",
        restart=True,
        gt=0,
        description="把自己的应用目录同步进用户中心、给系统租户开通的间隔（秒）",
    )
    signup_timezone: str = param(
        "Asia/Shanghai",
        name="signup.timezone",
        description="自助注册「每天封顶」按这个时区的自然日算",
    )
    sweep_interval_s: float = param(
        5.0,
        name="sweep.interval_s",
        restart=True,
        gt=0,
        description="推进租户操作的间隔（秒）",
    )
    lease_s: float = param(
        120.0,
        name="sweep.lease_s",
        restart=True,
        gt=0,
        description="一个实例推进一个租户操作的租约（秒）：崩了之后别的实例最多等这么久接手",
    )
    signup_sweep_s: float = param(
        3600.0,
        name="signup.sweep_s",
        restart=True,
        gt=0,
        description="清理自助注册限频计数的间隔（秒）",
    )

    def url_of(self, code: str) -> str:
        """一个登记了的系统的地址；运营中心自己是本机回环（自己的系统参数接口）。"""
        if code == "opscenter":
            return f"http://127.0.0.1:{self.http_port}"
        return str(getattr(self, f"{code}_url"))


@lru_cache
def get_settings() -> OpsSettings:
    return OpsSettings()
