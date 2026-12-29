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
    module_code: str
    after: tuple[str, ...] = ()
    optional: bool = False


C = Capability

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
    SystemSpec("message", "消息服务", (C.LIFECYCLE, C.SETTINGS), "OpsMessage"),
    SystemSpec("wiki", "Wiki", (C.LIFECYCLE, C.SETTINGS, C.JOBS), "OpsWiki", after=("coderepo",)),
    SystemSpec(
        "dataplatform",
        "数据平台",
        (C.LIFECYCLE, C.SETTINGS, C.JOBS, C.DATA_PIPELINE),
        "OpsDataPlatform",
        after=("report",),
        optional=True,
    ),
    SystemSpec("devicegw", "设备网关", (C.SETTINGS,), "OpsDevice"),
    SystemSpec("kms", "密钥管理", (C.SETTINGS, C.KEYS), "OpsKms"),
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

_NO_ADDRESS = [
    s.code for s in SYSTEMS if s.code != SELF and f"{s.code}_url" not in OpsSettings.model_fields
]
if _NO_ADDRESS:
    raise RuntimeError(f"这些系统在 settings.py 里没有地址：{_NO_ADDRESS}")


def system_registry(settings: OpsSettings) -> SystemRegistry:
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
