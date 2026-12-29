from __future__ import annotations

import logging
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import Any
from uuid import UUID

from atlas_base import localize, utcnow, uuid7
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ..audit import AuditLog
from ..check.package import Limits, RawPackage
from ..check.scanner import LayerResult
from ..check.service import PackageCheck
from ..db.models import Skill, SkillVersion
from ..errors import Conflict, Invalid, NotFound
from ..i18n import t
from ..schemas import (
    RevokedSkill,
    SkillCatalogItem,
    SkillDetailOut,
    SkillSummaryOut,
    SkillVersionAdminOut,
    SkillVersionBrief,
    SkillVersionOut,
    SkillVersionSummary,
)
from ..settings import SkillSettings
from ..store.objects import SkillStorage
from ..store.store import SkillStore
from ..versions.report import ScanReport
from ..versions.status import VersionStatus
from .pipeline import PublishPipeline
from .policy import ReviewPolicy
from .repository import SkillRepository

logger = logging.getLogger(__name__)

__all__ = ["MarketPackage", "SkillService", "limits_of"]

FILE_VIEW_MAX_BYTES = 1024 * 1024


def limits_of(settings: SkillSettings) -> Limits:
    return Limits(
        max_bytes=settings.skill_max_bytes,
        max_files=settings.skill_max_files,
        max_file_bytes=settings.skill_max_file_bytes,
    )


@dataclass(frozen=True)
class MarketPackage:
    slug: str
    version: int
    storage_key: str
    description: str
    frontmatter: dict[str, Any]
    content_hash: str
    size_bytes: int
    file_count: int
    has_scripts: bool
    files: list[dict[str, Any]]
    scan_result: dict[str, Any]
    published_by: str
    published_at: datetime


@dataclass
class SkillService:
    session: AsyncSession
    storage: SkillStorage
    settings: SkillSettings
    _drafts_to_delete: list[str] = field(default_factory=list, init=False, repr=False)

    def __post_init__(self) -> None:
        self.store = SkillStore(self.storage)
        self.repo = SkillRepository(self.session)
        self.policy = ReviewPolicy(allow_self_review=self.settings.allow_self_review)
        self.pipeline = PublishPipeline(self.repo, self.store)

    async def commit(self) -> None:
        await self.session.commit()
        drafts, self._drafts_to_delete = self._drafts_to_delete, []
        # 逐个：一次请求只处理一两份草稿，各删各的目录
        for prefix in drafts:
            await self.store.delete(prefix)

    async def ingest(
        self,
        pkg: RawPackage,
        *,
        source: str,
        actor: str,
        origin_url: str | None = None,
    ) -> SkillVersion:
        self.policy.check_source(source, origin_url)
        parsed = PackageCheck.parse(pkg, description_max=self.settings.skill_description_max_chars)
        skill = await self.repo.lock_skill(parsed.slug)
        if skill is None:
            skill = Skill(
                uuid=uuid7(),
                slug=parsed.slug,
                source=source,
                origin_url=origin_url,
                created_by=actor,
            )
            self.session.add(skill)
            await self._flush(t("upload.busy", slug=parsed.slug))
        else:
            self.policy.check_new_version(skill, source)
            in_flight = await self.repo.pending_of(skill)
            if in_flight is not None:
                raise Conflict(t("upload.pendingAs", slug=parsed.slug, in_flight=in_flight))
            same = await self.repo.same_content(skill, parsed.content_hash)
            if same is not None:
                raise Conflict(t("upload.sameContent", slug=parsed.slug, same=same))

        others = await self.repo.published_descriptions(except_skill=skill)
        upload_id = uuid7()
        prefix = await self.store.put_draft(str(upload_id), pkg.files)
        row = SkillVersion(
            uuid=upload_id,
            skill=skill,
            skill_uuid=skill.uuid,
            version=None,
            status=VersionStatus.PENDING_REVIEW,
            description=parsed.description,
            frontmatter=parsed.frontmatter,
            storage_key=prefix,
            content_hash=parsed.content_hash,
            size_bytes=parsed.size_bytes,
            file_count=len(parsed.files),
            has_scripts=parsed.has_scripts,
            files=parsed.files,
            scan_result=ScanReport.of(
                PackageCheck.content_scan(pkg),
                PackageCheck.similarity_scan(
                    parsed.description, others, threshold=self.settings.skill_similarity_warn
                ),
            ).as_json(),
            uploaded_by=actor,
        )
        self.session.add(row)
        await self._flush(t("upload.pending", slug=parsed.slug))
        AuditLog.record(
            self.session,
            actor=actor,
            action="skill.upload",
            target_kind="skill",
            target_id=parsed.slug,
            upload_id=str(upload_id),
            content_hash=parsed.content_hash,
            has_scripts=parsed.has_scripts,
        )
        return row

    async def _flush(self, conflict: str) -> None:
        try:
            await self.session.flush()
        except IntegrityError as exc:
            raise Conflict(conflict) from exc

    async def review(
        self, upload_id: UUID, *, reviewer: str, approve: bool, note: str
    ) -> SkillVersion:
        row = await self.repo.by_upload(upload_id, lock=True)
        if row.status != VersionStatus.PENDING_REVIEW:
            raise Conflict(t("upload.notPending", status=row.status))
        self.policy.check_reviewer(reviewer, row.uploaded_by)
        draft = row.storage_key
        row.review(reviewer, note, approve=approve)
        AuditLog.record(
            self.session,
            actor=reviewer,
            action="skill.approve" if approve else "skill.reject",
            target_kind="skill",
            target_id=row.slug,
            upload_id=str(row.uuid),
            note=note,
        )
        if approve:
            draft = await self.pipeline.publish(row, actor=reviewer)
        else:
            await self.session.flush()
        self._drafts_to_delete.append(draft)
        return row

    async def change_status(
        self, slug: str, version: int, *, action: str, actor: str, reason: str | None
    ) -> SkillVersion:
        row = await self.repo.version(slug, version, lock=True)
        row.change_status(action, reason)
        AuditLog.record(
            self.session,
            actor=actor,
            action=f"skill.{action}",
            target_kind="skill",
            target_id=slug,
            version=version,
            reason=reason,
        )
        await self.session.flush()
        return row

    async def adopt(self, slug: str, version: int, *, actor: str) -> SkillVersion:
        try:
            await self.repo.version(slug, version)
        except NotFound:
            pass
        else:
            raise Conflict(t("adopt.exists", slug=slug, version=version))
        prefix, files = await self.store.read_legacy(slug, version)
        if not files:
            raise NotFound(t("adopt.notFound", prefix=prefix))
        pkg = RawPackage(files=files)
        parsed = PackageCheck.parse(pkg, description_max=self.settings.skill_description_max_chars)
        if parsed.slug != slug:
            raise Invalid(t("adopt.nameMismatch", name=repr(parsed.slug), folder=repr(slug)))
        skill = await self.repo.lock_skill(slug)
        if skill is None:
            skill = Skill(uuid=uuid7(), slug=slug, source="builtin", created_by=actor)
            self.session.add(skill)
        now = utcnow()
        row = SkillVersion(
            skill=skill,
            skill_uuid=skill.uuid,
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
            scan_result=ScanReport.of(PackageCheck.content_scan(pkg), LayerResult())
            .reviewed("adopted", actor, now)
            .as_json(),
            uploaded_by=actor,
            reviewed_by=actor,
            reviewed_at=now,
            review_note="登记已有技能（adopt）",
            published_by=actor,
            published_at=now,
        )
        self.session.add(row)
        AuditLog.record(
            self.session,
            actor=actor,
            action="skill.adopt",
            target_kind="skill",
            target_id=slug,
            version=version,
            content_hash=parsed.content_hash,
        )
        await self.session.flush()
        return row

    async def install_from_market(self, pkg: MarketPackage, *, actor: str) -> bool:
        skill = await self.repo.lock_skill(pkg.slug)
        if skill is not None and skill.source != "market":
            raise Conflict(t("install.sameName", slug=pkg.slug, source=skill.source))
        if skill is None:
            skill = Skill(uuid=uuid7(), slug=pkg.slug, source="market", created_by=actor)
            self.session.add(skill)
            await self._flush(t("install.busy", slug=pkg.slug))
        else:
            try:
                await self.repo.version(pkg.slug, pkg.version)
            except NotFound:
                pass
            else:
                return False
        dst = await self.store.publish(pkg.storage_key, pkg.slug, pkg.version, pkg.file_count)
        self.session.add(
            SkillVersion(
                skill=skill,
                skill_uuid=skill.uuid,
                version=pkg.version,
                status=VersionStatus.PUBLISHED,
                description=pkg.description,
                frontmatter=pkg.frontmatter,
                storage_key=dst,
                content_hash=pkg.content_hash,
                size_bytes=pkg.size_bytes,
                file_count=pkg.file_count,
                has_scripts=pkg.has_scripts,
                files=pkg.files,
                scan_result=replace(ScanReport.from_json(pkg.scan_result), history=()).as_json(),
                uploaded_by=actor,
                reviewed_by=pkg.published_by,
                reviewed_at=pkg.published_at,
                review_note=localize(t("install.fromMarket")),
                published_by=actor,
                published_at=utcnow(),
            )
        )
        AuditLog.record(
            self.session,
            actor=actor,
            action="skill.install",
            target_kind="skill",
            target_id=pkg.slug,
            version=pkg.version,
            content_hash=pkg.content_hash,
        )
        await self.session.flush()
        return True

    async def installed_from_market(self) -> dict[str, list[int]]:
        return await self.repo.numbers_by_slug(source="market")

    async def rescan(self, slug: str, version: int, *, actor: str) -> SkillVersion:
        row = await self.repo.released(slug, version)
        result = PackageCheck.content_scan(
            RawPackage(files=await self.store.read_tree(row.storage_key))
        )
        row.report = row.report.rescanned(result, actor, utcnow())
        AuditLog.record(
            self.session,
            actor=actor,
            action="skill.rescan",
            target_kind="skill",
            target_id=slug,
            version=version,
            result=result.result,
        )
        await self.session.flush()
        return row

    async def catalog(self) -> list[SkillCatalogItem]:
        by_skill = _group(await self.repo.versions(runtime=True))
        items = []
        for skill in await self.repo.skills():
            versions = sorted(by_skill.get(skill.uuid, []), key=lambda v: v.version or 0)
            if not versions:
                continue
            latest = next(
                (v for v in reversed(versions) if v.status == VersionStatus.PUBLISHED), None
            )
            items.append(
                SkillCatalogItem(
                    slug=skill.slug,
                    source=skill.source,  # type: ignore[arg-type]
                    latest=latest.version if latest else None,
                    description=latest.description if latest else None,
                    has_scripts=latest.has_scripts if latest else None,
                    versions=[
                        SkillVersionBrief(version=v.version or 0, status=v.status)  # type: ignore[arg-type]
                        for v in versions
                    ],
                )
            )
        return items

    async def runtime_versions(self, slug: str) -> list[SkillVersionOut]:
        skill = await self._skill(slug)
        rows = await self.repo.versions(skill, runtime=True)
        return [_runtime_out(r) for r in sorted(rows, key=lambda v: v.version or 0)]

    async def runtime_version(self, slug: str, version: int) -> SkillVersionOut:
        return _runtime_out(await self.repo.released(slug, version))

    async def runtime_versions_of(self, refs: Iterable[tuple[str, int]]) -> list[SkillVersionOut]:
        return [_runtime_out(r) for r in await self.repo.released_many(refs)]

    async def revoked(self) -> list[RevokedSkill]:
        return [
            RevokedSkill(
                slug=r.slug, version=r.version or 0, reason=r.status_reason, at=r.updated_at
            )
            for r in await self.repo.revoked()
        ]

    async def summaries(self, user: str) -> list[SkillSummaryOut]:
        latest = {v.skill_uuid: v for v in await self.repo.latest_released()}
        pending = {v.skill_uuid: v for v in await self.repo.pending_uploads()}
        uploaded = await self.repo.skills_uploaded_by(user)
        return [
            SkillSummaryOut(
                slug=s.slug,
                source=s.source,  # type: ignore[arg-type]
                latest=_summary_out(latest.get(s.uuid)),
                pending=_summary_out(pending.get(s.uuid)),
                mine=s.created_by == user or s.uuid in uploaded,
            )
            for s in await self.repo.skills()
        ]

    async def admin_list(self) -> list[SkillDetailOut]:
        by_skill = _group(await self.repo.versions())
        return [_detail_out(s, by_skill.get(s.uuid, [])) for s in await self.repo.skills()]

    async def admin_detail(self, slug: str) -> SkillDetailOut:
        skill = await self._skill(slug)
        return _detail_out(skill, await self.repo.versions(skill))

    async def read_file(self, row: SkillVersion, path: str) -> bytes:
        meta = next((f for f in row.files if f["path"] == path), None)
        if meta is None:
            raise NotFound(t("file.notFound", path=path))
        if meta["size"] > FILE_VIEW_MAX_BYTES:
            raise Invalid(t("file.tooLarge", size=meta["size"]))
        if row.status == VersionStatus.REJECTED:
            raise NotFound(t("file.rejected"))
        try:
            return await self.store.read(row.storage_key, path)
        except Exception as exc:
            logger.warning("技能对象缺失：%s%s（%s）", row.storage_key, path, exc)
            raise NotFound(t("file.lost", path=path)) from exc

    async def version_for_view(
        self, *, slug: str | None = None, version: int | None = None, upload_id: UUID | None = None
    ) -> SkillVersion:
        if upload_id is not None:
            return await self.repo.by_upload(upload_id)
        assert slug is not None and version is not None
        return await self.repo.released(slug, version)

    async def _skill(self, slug: str) -> Skill:
        skill = await self.repo.skill(slug)
        if skill is None:
            raise NotFound(t("skill.notFound", slug=slug))
        return skill


def _group(rows: list[SkillVersion]) -> dict[UUID, list[SkillVersion]]:
    out: dict[UUID, list[SkillVersion]] = {}
    for row in rows:
        out.setdefault(row.skill_uuid, []).append(row)
    return out


def _runtime_out(row: SkillVersion) -> SkillVersionOut:
    return SkillVersionOut(
        slug=row.slug,
        version=row.version or 0,
        status=row.status,  # type: ignore[arg-type]
        description=row.description,
        content_hash=row.content_hash,
        size_bytes=row.size_bytes,
        file_count=row.file_count,
        has_scripts=row.has_scripts,
        files=row.files,  # type: ignore[arg-type]
        source=row.skill.source,  # type: ignore[arg-type]
        scan_result=row.scan_result,
        reviewed_by=row.reviewed_by,
        reviewed_at=row.reviewed_at,
        published_by=row.published_by,
        published_at=row.published_at,
        status_reason=row.status_reason,
        storage_key=row.storage_key,
    )


def _admin_out(row: SkillVersion) -> SkillVersionAdminOut:
    return SkillVersionAdminOut.model_validate(row, from_attributes=True)


def _summary_out(row: SkillVersion | None) -> SkillVersionSummary | None:
    if row is None:
        return None
    return SkillVersionSummary(
        id=row.uuid,
        version=row.version,
        status=row.status,  # type: ignore[arg-type]
        description=row.description,
        has_scripts=row.has_scripts,
        published_at=row.published_at,
    )


def _detail_out(skill: Skill, rows: list[SkillVersion]) -> SkillDetailOut:
    published = [r.version for r in rows if r.status == VersionStatus.PUBLISHED and r.version]
    return SkillDetailOut(
        slug=skill.slug,
        source=skill.source,  # type: ignore[arg-type]
        origin_url=skill.origin_url,
        created_by=skill.created_by,
        created_at=skill.created_at,
        latest=max(published) if published else None,
        versions=[_admin_out(r) for r in rows],
    )
