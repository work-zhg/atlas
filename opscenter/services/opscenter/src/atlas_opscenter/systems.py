from __future__ import annotations

from dataclasses import dataclass
from functools import partial

from .gateway import Capability, SystemEntry, SystemRegistry
from .i18n import t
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
    SystemSpec("usercenter", t("system.usercenter"), (C.USER_CENTER, C.SETTINGS), "OpsUserCenter"),
    SystemSpec(
        "atlas",
        "Atlas",
        (C.LIFECYCLE, C.CAPACITY, C.SETTINGS, C.JOBS, C.RUNTIME_ENV),
        "OpsAtlas",
        after=("modelgateway", "skill", "mcpgateway"),
    ),
    SystemSpec(
        "knowledge",
        t("system.knowledge"),
        (C.LIFECYCLE, C.CAPACITY, C.SETTINGS, C.JOBS),
        "OpsKnowledge",
    ),
    SystemSpec("skill", t("system.skill"), (C.LIFECYCLE, C.SETTINGS, C.SKILL_MARKET), "OpsSkill"),
    SystemSpec("mcpgateway", t("system.mcpgateway"), (C.LIFECYCLE, C.SETTINGS, C.JOBS), "OpsMcp"),
    SystemSpec(
        "modelgateway",
        t("system.modelgateway"),
        (C.LIFECYCLE, C.SETTINGS, C.JOBS, C.MODEL_MARKET),
        "OpsModel",
    ),
    SystemSpec(
        "memory", t("system.memory"), (C.LIFECYCLE, C.SETTINGS, C.MEMORY_SCOPES), "OpsMemory"
    ),
    SystemSpec("teamflow", "AI TeamFlow", (C.LIFECYCLE, C.SETTINGS, C.JOBS), "OpsTeamFlow"),
    SystemSpec("coderepo", t("system.coderepo"), (C.LIFECYCLE, C.SETTINGS), "OpsCodeRepo"),
    SystemSpec("report", t("system.report"), (C.LIFECYCLE, C.SETTINGS, C.JOBS), "OpsReport"),
    SystemSpec("message", t("system.message"), (C.LIFECYCLE, C.SETTINGS), "OpsMessage"),
    SystemSpec("wiki", "Wiki", (C.LIFECYCLE, C.SETTINGS, C.JOBS), "OpsWiki", after=("coderepo",)),
    SystemSpec(
        "dataplatform",
        t("system.dataplatform"),
        (C.LIFECYCLE, C.SETTINGS, C.JOBS, C.DATA_PIPELINE),
        "OpsDataPlatform",
        after=("report", "monitoring"),
        optional=True,
    ),
    SystemSpec("devicegw", t("system.devicegw"), (C.SETTINGS,), "OpsDevice"),
    SystemSpec("kms", t("system.kms"), (C.SETTINGS, C.KEYS), "OpsKms"),
    SystemSpec(
        "monitoring",
        t("system.monitoring"),
        (C.LIFECYCLE, C.SETTINGS, C.JOBS, C.ALERTING),
        "OpsMonitoring",
        optional=True,
    ),
    SystemSpec(
        "logquery",
        t("system.logquery"),
        (C.SETTINGS, C.JOBS, C.LOG_QUERY),
        "OpsLogQuery",
        optional=True,
    ),
    SystemSpec(SELF, t("app.name"), (C.SETTINGS,), "OpsCenter"),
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
