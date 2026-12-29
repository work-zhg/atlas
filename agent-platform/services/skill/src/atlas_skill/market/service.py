from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass

from atlas_base import said, spelled, utcnow, uuid7
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..check.package import RawPackage
from ..check.service import PackageCheck
from ..db.models import MarketSkill, MarketSkillVersion
from ..errors import Conflict, Invalid, NotFound
from ..i18n import t
from ..schemas import (
    MarketInstalled,
    MarketInstallReport,
    MarketSkillOut,
    MarketSkipped,
    MarketVersionOut,
)
from ..settings import SkillSettings
from ..store.objects import SkillStorage
from ..store.store import SkillStore
from ..versions.report import ScanReport
from ..versions.service import MarketPackage, SkillService
from ..versions.status import VersionStatus

logger = logging.getLogger(__name__)

__all__ = ["MarketService", "parse_ref"]


def parse_ref(ref: str) -> tuple[str, int | None]:
    slug, _, version = ref.strip().partition("@")
    if not slug:
        raise Invalid(t("reference.format", ref=repr(ref)))
    if not version:
        return slug, None
    try:
        return slug, int(version.removeprefix("v"))
    except ValueError as exc:
        raise Invalid(t("reference.version", ref=repr(ref))) from exc


@dataclass
class MarketService:
    session: AsyncSession
    storage: SkillStorage
    settings: SkillSettings

    def __post_init__(self) -> None:
        self.store = SkillStore(self.storage)

    async def publish(self, pkg: RawPackage, *, actor: str) -> MarketSkillVersion:
        parsed = PackageCheck.parse(pkg, description_max=self.settings.skill_description_max_chars)
        skill = await self.session.scalar(
            select(MarketSkill).where(MarketSkill.slug == parsed.slug).with_for_update()
        )
        if skill is None:
            skill = MarketSkill(uuid=uuid7(), slug=parsed.slug, created_by=actor)
            self.session.add(skill)
            await self.session.flush()
        same = await self.session.scalar(
            select(MarketSkillVersion.version).where(
                MarketSkillVersion.market_skill_uuid == skill.uuid,
                MarketSkillVersion.content_hash == parsed.content_hash,
            )
        )
        if same is not None:
            raise Conflict(t("market.sameContent", slug=parsed.slug, same=same))
        current = await self.session.scalar(
            select(func.max(MarketSkillVersion.version)).where(
                MarketSkillVersion.market_skill_uuid == skill.uuid
            )
        )
        version = (current or 0) + 1
        prefix = await self.store.put_market(parsed.slug, version, pkg.files)
        now = utcnow()
        row = MarketSkillVersion(
            skill=skill,
            market_skill_uuid=skill.uuid,
            version=version,
            status=VersionStatus.PUBLISHED,
            description=parsed.description,
            frontmatter=parsed.frontmatter,
            storage_key=prefix,
            content_hash=parsed.content_hash,
            size_bytes=parsed.size_bytes,
            file_count=len(parsed.files),
            has_scripts=parsed.has_scripts,
            files=parsed.files,
            scan_result=ScanReport.of(PackageCheck.content_scan(pkg))
            .reviewed("market", actor, now)
            .as_json(),
            published_by=actor,
            published_at=now,
        )
        self.session.add(row)
        await self.session.flush()
        return row

    async def revoke(self, slug: str, version: int, *, reason: str) -> MarketSkillVersion:
        if not reason:
            raise Invalid(t("market.takedownNeedsReason"))
        row = await self._version(slug, version)
        row.status, row.status_reason = VersionStatus.REVOKED, reason
        await self.session.flush()
        return row

    async def listing(self) -> list[MarketSkillOut]:
        skills = (await self.session.scalars(select(MarketSkill).order_by(MarketSkill.slug))).all()
        rows = (await self.session.scalars(select(MarketSkillVersion))).all()
        by_skill: dict[object, list[MarketSkillVersion]] = {}
        for row in rows:
            by_skill.setdefault(row.market_skill_uuid, []).append(row)
        out = []
        for skill in skills:
            versions = sorted(by_skill.get(skill.uuid, []), key=lambda v: v.version)
            latest = next(
                (v for v in reversed(versions) if v.status == VersionStatus.PUBLISHED), None
            )
            out.append(
                MarketSkillOut(
                    slug=skill.slug,
                    latest=latest.version if latest else None,
                    description=latest.description if latest else None,
                    versions=[_version_out(v) for v in versions],
                )
            )
        return out

    async def for_tenant(self) -> list[MarketSkillOut]:
        installed = await self._tenant_skills().installed_from_market()
        out = []
        for item in await self.listing():
            published = [v for v in item.versions if v.status == VersionStatus.PUBLISHED]
            if not published:
                continue
            mine = sorted(installed.get(item.slug, []))
            out.append(item.model_copy(update={"versions": published, "installed": mine}))
        return out

    async def install(self, slug: str, version: int | None, *, actor: str) -> MarketInstalled:
        market = (await self._find([(slug, version)])).get((slug, version))
        return await self._install(slug, version, market, actor=actor)

    async def _install(
        self, slug: str, version: int | None, market: MarketSkillVersion | None, *, actor: str
    ) -> MarketInstalled:
        if market is None:
            raise NotFound(
                t("market.versionNotFound", slug=slug, version=version)
                if version
                else t("market.notPublished", slug=slug)
            )
        if market.status != VersionStatus.PUBLISHED:
            raise Conflict(t("market.takenDown", slug=slug, version=market.version))
        copied = await self._tenant_skills().install_from_market(
            MarketPackage(
                slug=slug,
                version=market.version,
                storage_key=market.storage_key,
                description=market.description,
                frontmatter=market.frontmatter,
                content_hash=market.content_hash,
                size_bytes=market.size_bytes,
                file_count=market.file_count,
                has_scripts=market.has_scripts,
                files=market.files,
                scan_result=market.scan_result,
                published_by=market.published_by,
                published_at=market.published_at,
            ),
            actor=actor,
        )
        return MarketInstalled(slug=slug, version=market.version, copied=copied)

    def _tenant_skills(self) -> SkillService:
        return SkillService(session=self.session, storage=self.storage, settings=self.settings)

    async def install_many(self, refs: list[str], *, actor: str) -> list[MarketInstalled]:
        wanted = [parse_ref(r) for r in refs]
        found = await self._find(wanted)
        out = []
        # 逐个：每个技能要在对象存储里拷自己的目录，再登记成租户的版本
        for slug, version in wanted:
            market = found.get((slug, version))
            if version is None and market is None:
                logger.warning("技能市场里的 %s 没有已发布的版本，跳过", slug)
                continue
            out.append(await self._install(slug, version, market, actor=actor))
        return out

    async def install_listed(self, refs: list[str], *, actor: str) -> MarketInstallReport:
        report = MarketInstallReport()
        wanted = [parse_ref(r) for r in refs]
        found = await self._find(wanted)
        # 逐个：各自拷目录、各自一个保存点，一个装不上不影响别的
        for ref, key in zip(refs, wanted, strict=True):
            try:
                async with self.session.begin_nested():
                    done = await self._install(*key, found.get(key), actor=actor)
                report.installed.append(done)
            except (NotFound, Conflict) as exc:
                why = said(exc)
                report.skipped.append(
                    MarketSkipped(ref=ref, reason=str(why), translations=spelled(reason=why))
                )
        return report

    async def _version(self, slug: str, version: int) -> MarketSkillVersion:
        row = await self.session.scalar(
            select(MarketSkillVersion)
            .join(MarketSkill, MarketSkill.uuid == MarketSkillVersion.market_skill_uuid)
            .where(MarketSkill.slug == slug, MarketSkillVersion.version == version)
        )
        if row is None:
            raise NotFound(t("market.versionNotFound", slug=slug, version=version))
        return row

    async def _find(
        self, refs: Sequence[tuple[str, int | None]]
    ) -> dict[tuple[str, int | None], MarketSkillVersion]:
        if not refs:
            return {}
        rows = await self.session.execute(
            select(MarketSkill.slug, MarketSkillVersion)
            .join(MarketSkillVersion, MarketSkillVersion.market_skill_uuid == MarketSkill.uuid)
            .where(MarketSkill.slug.in_({slug for slug, _ in refs}))
            .order_by(MarketSkillVersion.version)
        )
        out: dict[tuple[str, int | None], MarketSkillVersion] = {}
        for slug, row in rows:
            out[(slug, row.version)] = row
            if row.status == VersionStatus.PUBLISHED:
                out[(slug, None)] = row
        return out


def _version_out(row: MarketSkillVersion) -> MarketVersionOut:
    return MarketVersionOut.model_validate(row, from_attributes=True)
