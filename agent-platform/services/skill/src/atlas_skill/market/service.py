"""MarketService：技能市场（用户 2026-11-19 定）。

产品自带的技能（浏览器、computer use……）不属于任何租户。

    发布   运营中心经运营接口上传，发布即生效（运营中心就是审核人），版本号在市场里递增
    安装   租户从市场拷一个版本进来：对象拷到 {租户}/_skills/{slug}/{version}/，在租户里登记成
           来源 market 的已发布版本，版本号与市场一致 —— 系统参数里写的「browser@3」在每个装了
           v3 的租户里都指同一份内容
    开通   新租户装哪些由 Atlas 的配置定（setup.skills）：Atlas 开通时经内部接口按清单装
           （install_listed）；市场里不再标「默认安装」（用户 12-09 定：只在一处配置）
    下架   市场里下架只是不能再装；已经装进租户的是租户自己的了，要停用由租户自己停

★ 拷贝而不是引用：装进来以后就是租户的技能（审计、停用都在租户里），市场后来改了不会悄悄改变
  租户正在用的内容；运行时也只认租户里的技能，不跨租户读。
★ 市场的 slug 装进租户后就被它占用：租户自己有同名技能（来源不是 market）时安装报冲突；
  来源是 market 的技能不能在租户里上传新版本（versions/policy.py），新版本从市场装。
★ 装进租户的那一步交给技能版本（install_from_market）：技能、版本的表只有技能版本领域写。
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..check.package import RawPackage
from ..check.service import PackageCheck
from ..db.models import MarketSkill, MarketSkillVersion
from ..db.types import utcnow, uuid7
from ..errors import Conflict, Invalid, NotFound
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
    """「slug」或「slug@版本」。"""
    slug, _, version = ref.strip().partition("@")
    if not slug:
        raise Invalid(f"技能写法不对：{ref!r}（slug 或 slug@版本）")
    if not version:
        return slug, None
    try:
        return slug, int(version.removeprefix("v"))
    except ValueError as exc:
        raise Invalid(f"技能写法不对：{ref!r}（版本要是数字）") from exc


@dataclass
class MarketService:
    session: AsyncSession
    storage: SkillStorage
    settings: SkillSettings

    def __post_init__(self) -> None:
        self.store = SkillStore(self.storage)

    # ================================================================ 市场（运营接口）

    async def publish(self, pkg: RawPackage, *, actor: str) -> MarketSkillVersion:
        """上传一个新版本，直接发布。内容扫描照做、结果记下来（运营中心上传前自己看过）。"""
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
            raise Conflict(f"内容与市场里的 {parsed.slug} v{same} 完全相同，不需要发新版本")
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
            raise Invalid("下架必须写明原因")
        row = await self._version(slug, version)
        row.status, row.status_reason = VersionStatus.REVOKED, reason
        await self.session.flush()
        return row

    async def listing(self) -> list[MarketSkillOut]:
        """市场里的全部技能和版本（不分租户；租户视角的「已安装」由 for_tenant 补上）。"""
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

    # ================================================================ 租户（在租户的上下文里调）

    async def for_tenant(self) -> list[MarketSkillOut]:
        """市场里还能装的（已发布）技能，带上本租户已经装了哪些版本。"""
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
        """把市场里的一个版本拷进当前租户（技能版本领域登记成本租户的技能）。幂等。"""
        market = (await self._find([(slug, version)])).get((slug, version))
        return await self._install(slug, version, market, actor=actor)

    async def _install(
        self, slug: str, version: int | None, market: MarketSkillVersion | None, *, actor: str
    ) -> MarketInstalled:
        if market is None:
            raise NotFound(
                f"技能市场里没有 {slug} v{version}" if version else f"技能市场里没有已发布的 {slug}"
            )
        if market.status != VersionStatus.PUBLISHED:
            raise Conflict(f"技能市场里的 {slug} v{market.version} 已下架，不能安装")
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
        """按清单装（slug = 最新的已发布版本）。市场里没有已发布版本的跳过（记日志）。"""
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
        """开通新租户时按清单装（Atlas 的配置 setup.skills）：一个装不上不影响别的，逐个说明原因。

        装不上 = 市场里没有、已下架、租户里已有同名的自己的技能（多租户之前登记的那种）。
        """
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
                report.skipped.append(MarketSkipped(ref=ref, reason=str(exc)))
        return report

    # ================================================================ 内部

    async def _version(self, slug: str, version: int) -> MarketSkillVersion:
        row = await self.session.scalar(
            select(MarketSkillVersion)
            .join(MarketSkill, MarketSkill.uuid == MarketSkillVersion.market_skill_uuid)
            .where(MarketSkill.slug == slug, MarketSkillVersion.version == version)
        )
        if row is None:
            raise NotFound(f"技能市场里没有 {slug} v{version}")
        return row

    async def _find(
        self, refs: Sequence[tuple[str, int | None]]
    ) -> dict[tuple[str, int | None], MarketSkillVersion]:
        """（slug，版本）→ 市场里的那一版，一次查完；版本 None = 最新的已发布。没有的不在里面。"""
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
                out[(slug, None)] = row  # 按版本号从小到大：最后留下的就是最新的
        return out


def _version_out(row: MarketSkillVersion) -> MarketVersionOut:
    return MarketVersionOut.model_validate(row, from_attributes=True)
