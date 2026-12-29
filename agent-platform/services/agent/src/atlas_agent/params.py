from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any
from uuid import UUID

from atlas_appconfig import AppConfig, ConfigKey, ConfigScope, param_keys
from atlas_engine.contracts.spec import SkillRefSpec
from atlas_tenancy import TenantScope

from .browser.plan import BrowserConfig, SkillPick, parse_skill_ref
from .device.files import FileLimits
from .i18n import t

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

    from .settings import Settings

__all__ = ["RuntimeConfig", "RuntimeKeys", "WorkspaceLimits"]

logger = logging.getLogger(__name__)

_MB = 1024 * 1024


@dataclass(frozen=True)
class RuntimeKeys:
    sandbox_quota: ConfigKey[int]
    sandbox_images: ConfigKey[list[str]]
    bench_images: ConfigKey[list[str]]
    default_agent: ConfigKey[str]
    upload_max_mb: ConfigKey[int]
    quota_mb: ConfigKey[int]
    runs_per_person: ConfigKey[int]
    default_running_runs: ConfigKey[int]
    default_sandboxes: ConfigKey[int]
    default_storage_mb: ConfigKey[int]
    device_preview_max_mb: ConfigKey[int]
    device_download_max_mb: ConfigKey[int]
    browser_sandbox_image: ConfigKey[str]
    browser_cli_image: ConfigKey[str]
    browser_skill: ConfigKey[str]
    browser_computer_use_skill: ConfigKey[str]
    setup_skills: ConfigKey[list[str]]
    setup_mcp_services: ConfigKey[str]
    general_agent: ConfigKey[str]

    @classmethod
    def of(cls, settings: Settings) -> RuntimeKeys:
        return cls(
            sandbox_quota=ConfigKey(
                "capacity.sandboxes_per_person",
                int,
                default=settings.sandbox_quota_per_user,
                description=t("param.sandboxesPerPerson"),
                scope=ConfigScope.TENANT,
            ),
            sandbox_images=ConfigKey(
                "sandbox.image_allow_prefixes",
                list[str],
                default=list(settings.sandbox_image_allow_prefixes),
                description=t("param.strictImages"),
            ),
            bench_images=ConfigKey(
                "sandbox.bench_image_allow_prefixes",
                list[str],
                default=list(settings.sandbox_bench_image_allow_prefixes),
                description=t("param.benchImages"),
            ),
            default_agent=ConfigKey(
                "tenant.default_agent",
                str,
                default="",
                description=t("param.defaultAgent"),
                scope=ConfigScope.TENANT,
            ),
            upload_max_mb=ConfigKey(
                "workspace.upload_max_mb",
                int,
                default=settings.workspace_upload_max_mb,
                description=t("param.uploadMax"),
            ),
            quota_mb=ConfigKey(
                "capacity.storage_mb_per_person",
                int,
                default=settings.workspace_quota_mb,
                description=(t("param.storagePerPerson")),
                scope=ConfigScope.TENANT,
            ),
            runs_per_person=ConfigKey(
                "capacity.runs_per_person",
                int,
                default=0,
                description=t("param.runsPerPerson"),
                scope=ConfigScope.TENANT,
            ),
            default_running_runs=ConfigKey(
                "capacity.default_running_runs",
                int,
                default=0,
                description=t("param.defaultRuns"),
            ),
            default_sandboxes=ConfigKey(
                "capacity.default_sandboxes",
                int,
                default=0,
                description=t("param.defaultSandboxes"),
            ),
            default_storage_mb=ConfigKey(
                "capacity.default_storage_mb",
                int,
                default=0,
                description=t("param.defaultStorage"),
            ),
            device_preview_max_mb=ConfigKey(
                "device.preview_max_mb",
                int,
                default=settings.device_preview_max_mb,
                description=t("param.previewMax"),
            ),
            device_download_max_mb=ConfigKey(
                "device.download_max_mb",
                int,
                default=settings.device_download_max_mb,
                description=t("param.downloadMax"),
            ),
            browser_sandbox_image=ConfigKey(
                "browser.sandbox_image",
                str,
                default=settings.browser_sandbox_image,
                description=t("param.browserSandboxImage"),
            ),
            browser_cli_image=ConfigKey(
                "browser.cli_image",
                str,
                default=settings.browser_cli_image,
                description=(t("param.browserCliImage")),
            ),
            browser_skill=ConfigKey(
                "browser.skill",
                str,
                default=settings.browser_skill,
                description=(t("param.browserSkill")),
            ),
            browser_computer_use_skill=ConfigKey(
                "browser.computer_use_skill",
                str,
                default=settings.browser_computer_use_skill,
                description=(t("param.computerUseSkill")),
            ),
            setup_skills=ConfigKey(
                "setup.skills",
                list[str],
                default=[],
                description=(t("param.setupSkills")),
            ),
            setup_mcp_services=ConfigKey(
                "setup.mcp_services",
                str,
                default="",
                description=(t("param.setupMcpServices")),
                secret=True,
            ),
            general_agent=ConfigKey(
                "setup.general_agent",
                str,
                default="",
                description=(t("param.setupAgent")),
            ),
        )

    def all(self) -> list[ConfigKey[Any]]:
        return [
            self.sandbox_quota,
            self.sandbox_images,
            self.bench_images,
            self.default_agent,
            self.upload_max_mb,
            self.quota_mb,
            self.runs_per_person,
            self.default_running_runs,
            self.default_sandboxes,
            self.default_storage_mb,
            self.device_preview_max_mb,
            self.device_download_max_mb,
            self.browser_sandbox_image,
            self.browser_cli_image,
            self.browser_skill,
            self.browser_computer_use_skill,
            self.setup_skills,
            self.setup_mcp_services,
            self.general_agent,
        ]


@dataclass(frozen=True)
class WorkspaceLimits:
    upload_max: int
    quota: int


class RuntimeConfig:
    def __init__(self, settings: Settings, sessions: async_sessionmaker[AsyncSession]) -> None:
        self.keys = RuntimeKeys.of(settings)
        self.config = AppConfig(sessions, [*self.keys.all(), *param_keys(type(settings))])
        self._settings = settings

    async def sandbox_quota(self) -> int:
        return await self.config.get(self.keys.sandbox_quota, tenant_uuid=TenantScope.require())

    async def default_agent(self) -> str:
        return await self.config.get(self.keys.default_agent, tenant_uuid=TenantScope.require())

    async def default_agent_id(self) -> UUID | None:
        try:
            return UUID(await self.default_agent())
        except ValueError:
            return None

    async def set_default_agent(self, agent_id: str, *, by: str) -> None:
        tenant = TenantScope.require()
        entry = await self.config.entry(self.keys.default_agent.name, tenant_uuid=tenant)
        await self.config.set(
            self.keys.default_agent.name,
            agent_id or None,
            tenant_uuid=tenant,
            expected_version=entry.item.version,
            by=by,
        )

    async def workspace_limits(self) -> WorkspaceLimits:
        upload, quota = await self.config.get_many(
            self.keys.upload_max_mb, self.keys.quota_mb, tenant_uuid=TenantScope.require()
        )
        return WorkspaceLimits(upload_max=max(upload, 0) * _MB, quota=max(quota, 0) * _MB)

    async def capacity_defaults(self) -> tuple[int, int, int]:
        runs, sandboxes, storage = await self.config.get_many(
            self.keys.default_running_runs,
            self.keys.default_sandboxes,
            self.keys.default_storage_mb,
        )
        return max(runs, 0), max(sandboxes, 0), max(storage, 0) * _MB

    async def per_person(self) -> tuple[int, int, int]:
        runs, sandboxes, storage = await self.config.get_many(
            self.keys.runs_per_person,
            self.keys.sandbox_quota,
            self.keys.quota_mb,
            tenant_uuid=TenantScope.require(),
        )
        return max(runs, 0), max(sandboxes, 0), max(storage, 0) * _MB

    async def device_file_limits(self) -> FileLimits:
        preview, download = await self.config.get_many(
            self.keys.device_preview_max_mb, self.keys.device_download_max_mb
        )
        return FileLimits(preview_max_mb=max(preview, 0), download_max_mb=max(download, 0))

    async def browser_config(self) -> BrowserConfig:
        sandbox_image, cli_image, skill, computer_use = await self.config.get_many(
            self.keys.browser_sandbox_image,
            self.keys.browser_cli_image,
            self.keys.browser_skill,
            self.keys.browser_computer_use_skill,
        )
        return BrowserConfig(
            sandbox_image=sandbox_image,
            cli_image=cli_image,
            skill=await self._installed("browser.skill", _skill_ref("browser.skill", skill)),
            computer_use_skill=await self._installed(
                "browser.computer_use_skill",
                _skill_ref("browser.computer_use_skill", computer_use),
            ),
        )

    async def _installed(self, key: str, pick: SkillPick | None) -> SkillRefSpec | None:
        if pick is None:
            return None
        from .skills import skill_directory

        directory = skill_directory(self._settings)
        if pick.version is None:
            try:
                found = await directory.latest(pick.slug) if directory.configured else None
            except Exception:
                logger.warning("查技能 %s 的最新版本失败，这一轮不带", pick.slug, exc_info=True)
                return None
            if found is None:
                logger.warning("运行期配置 %s 指向的技能 %s 本租户没有装，当作不带", key, pick.slug)
                return None
            return SkillRefSpec(slug=found.slug, version=found.version)
        ref = SkillRefSpec(slug=pick.slug, version=pick.version)
        if not directory.configured:
            return ref
        try:
            await directory.get(ref.slug, ref.version)
        except LookupError:
            logger.warning(
                "运行期配置 %s 指向的技能 %s@v%s 本租户没有装，当作不带",
                key,
                ref.slug,
                ref.version,
            )
            return None
        except Exception:
            logger.warning("查技能 %s@v%s 是否已装失败，照旧带上", ref.slug, ref.version)
        return ref

    async def image_allow_prefixes(self) -> dict[str, list[str]]:
        strict, bench = await self.config.get_many(self.keys.sandbox_images, self.keys.bench_images)
        return {"strict": strict, "bench": bench}


def _skill_ref(key: str, raw: str) -> SkillPick | None:
    try:
        return parse_skill_ref(raw)
    except ValueError:
        logger.warning("运行期配置 %s 格式不对：%r，当作不带这个技能", key, raw)
        return None
