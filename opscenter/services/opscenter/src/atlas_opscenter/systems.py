"""登记了哪些系统（c4-model/opscenter/code-gateway.html · SystemRegistry）。

编码、名字、声明了哪几组能力、运营中心里的模块、开通顺序都随代码定：加一种能力得先有对应的运营接口，
加一个系统得先给它写接入，改这些本来就要发版。各系统的地址是系统参数（settings.py 的
systems.<编码>.base_url），运营中心「系统参数」里改，改了不用重启。

★ 每个系统有自己的运营页面（站点 <编码>-ops-web，地址 /<编码>-ops-ui），代码在各产品目录里、归它的
  团队；这里加一个系统，那边就要加一个站点（scripts/tests/test_ops_ui.py 核对）。
★ 运营中心自己也登记成一个系统（只有系统参数这一组能力）：它自己的系统参数和别的系统一样，
  在自己的「系统参数」页里改。地址是本机回环，不用配，也就不会出现「地址配错了改不回来」。
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import partial

from .gateway import Capability, SystemEntry, SystemRegistry
from .settings import OpsSettings

__all__ = ["SELF", "SYSTEMS", "SystemSpec", "system_registry"]

SELF = "opscenter"


@dataclass(frozen=True)
class SystemSpec:
    code: str
    name: str
    capabilities: tuple[Capability, ...]
    #: 这个系统在运营中心里那个模块的数据编码（用户中心里授它的「全部」级别，access.py）
    module_code: str
    #: 开通时这个系统的「创建」要等哪些系统先做完（新租户初始化的依赖，如 Atlas 的通用助手要用
    #: 模型平台加进来的默认模型）
    after: tuple[str, ...] = ()
    #: 可以不部署：地址留空就当没有它
    optional: bool = False


C = Capability

#: 按登记顺序：开通、删除时依次调（关闭时反向，setup.SystemOrder）。
#: TeamFlow 排在 Atlas 后面：删租户时它要先向 Atlas 释放流程空间
SYSTEMS: tuple[SystemSpec, ...] = (
    SystemSpec("usercenter", "用户中心", (C.USER_CENTER, C.SETTINGS), "OpsUserCenter"),
    SystemSpec(
        "atlas",
        "Atlas",
        (C.LIFECYCLE, C.CAPACITY, C.SETTINGS, C.JOBS, C.RUNTIME_ENV),
        "OpsAtlas",
        after=("modelgateway", "skill", "mcpgateway"),
    ),
    SystemSpec(
        "knowledge", "知识库", (C.LIFECYCLE, C.CAPACITY, C.SETTINGS, C.JOBS), "OpsKnowledge"
    ),
    SystemSpec("skill", "技能", (C.LIFECYCLE, C.SETTINGS, C.SKILL_MARKET), "OpsSkill"),
    SystemSpec("mcpgateway", "MCP 网关", (C.LIFECYCLE, C.SETTINGS, C.JOBS), "OpsMcp"),
    SystemSpec(
        "modelgateway", "模型平台", (C.LIFECYCLE, C.SETTINGS, C.JOBS, C.MODEL_MARKET), "OpsModel"
    ),
    SystemSpec("memory", "记忆服务", (C.LIFECYCLE, C.SETTINGS, C.MEMORY_SCOPES), "OpsMemory"),
    SystemSpec("teamflow", "AI TeamFlow", (C.LIFECYCLE, C.SETTINGS, C.JOBS), "OpsTeamFlow"),
    SystemSpec("coderepo", "代码仓库", (C.LIFECYCLE, C.SETTINGS), "OpsCodeRepo"),
    SystemSpec("report", "报表平台", (C.LIFECYCLE, C.SETTINGS, C.JOBS), "OpsReport"),
    # 排在报表平台后面：开通企业时要把发布库登记成报表平台的一个分析库；关闭时反过来，先撤再清
    SystemSpec(
        "dataplatform",
        "数据平台",
        (C.LIFECYCLE, C.SETTINGS, C.JOBS, C.DATA_PIPELINE),
        "OpsDataPlatform",
        after=("report",),
        # 要一套 StarRocks，小机器上可以不装
        optional=True,
    ),
    SystemSpec("devicegw", "设备网关", (C.SETTINGS,), "OpsDevice"),
    # 这两个里没有企业的数据（没有 LIFECYCLE）。要先有 Prometheus、日志库，可以不装
    SystemSpec(
        "monitoring",
        "监控告警",
        (C.SETTINGS, C.JOBS, C.ALERTING),
        "OpsMonitoring",
        optional=True,
    ),
    SystemSpec(
        "logquery", "日志查询", (C.SETTINGS, C.JOBS, C.LOG_QUERY), "OpsLogQuery", optional=True
    ),
    SystemSpec(SELF, "运营中心", (C.SETTINGS,), "OpsCenter"),
)

# 每个登记的系统（自己除外）都要在 settings 里有地址字段：加系统时漏了，启动就报错
_NO_ADDRESS = [
    s.code for s in SYSTEMS if s.code != SELF and f"{s.code}_url" not in OpsSettings.model_fields
]
if _NO_ADDRESS:
    raise RuntimeError(f"这些系统在 settings.py 里没有地址：{_NO_ADDRESS}")


def system_registry(settings: OpsSettings) -> SystemRegistry:
    """代码里的登记 + 系统参数里的地址。地址每次用时现取：运营中心改了系统参数，几秒后生效。"""
    return SystemRegistry(
        [
            SystemEntry(
                s.code,
                s.name,
                frozenset(s.capabilities),
                s.module_code,
                s.after,
                s.optional,
                address=partial(settings.url_of, s.code),
            )
            for s in SYSTEMS
        ]
    )
