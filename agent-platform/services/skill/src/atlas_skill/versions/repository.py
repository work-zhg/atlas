from __future__ import annotations

from collections.abc import Iterable
from uuid import UUID

from sqlalchemy import func, select, tuple_
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import load_only

from ..db.models import RUNTIME_VISIBLE, Skill, SkillVersion
from ..errors import NotFound
from ..i18n import t
from ..versions.status import VersionStatus

__all__ = ["SkillRepository"]

_SUMMARY = load_only(
    SkillVersion.uuid,
    SkillVersion.skill_uuid,
    SkillVersion.version,
    SkillVersion.status,
    SkillVersion.description,
    SkillVersion.has_scripts,
    SkillVersion.published_at,
    raiseload=True,
)


class SkillRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def skill(self, slug: str) -> Skill | None:
        return await self.session.scalar(select(Skill).where(Skill.slug == slug))

    async def lock_skill(self, slug: str) -> Skill | None:
        return await self.session.scalar(select(Skill).where(Skill.slug == slug).with_for_update())

    async def skills(self) -> list[Skill]:
        return list(await self.session.scalars(select(Skill).order_by(Skill.slug)))

    async def by_upload(self, upload_id: UUID, *, lock: bool = False) -> SkillVersion:
        stmt = select(SkillVersion).where(SkillVersion.uuid == upload_id)
        if lock:
            stmt = stmt.with_for_update(of=SkillVersion)
        row = await self.session.scalar(stmt)
        if row is None:
            raise NotFound(t("upload.notFound", upload_id=upload_id))
        return row

    async def version(self, slug: str, version: int, *, lock: bool = False) -> SkillVersion:
        stmt = (
            select(SkillVersion)
            .join(Skill, Skill.uuid == SkillVersion.skill_uuid)
            .where(Skill.slug == slug, SkillVersion.version == version)
        )
        if lock:
            stmt = stmt.with_for_update(of=SkillVersion)
        row = await self.session.scalar(stmt)
        if row is None:
            raise NotFound(t("version.notFound", slug=slug, version=version))
        return row

    async def released(self, slug: str, version: int) -> SkillVersion:
        row = await self.version(slug, version)
        if not row.runtime_visible:
            raise NotFound(t("version.notFound", slug=slug, version=version))
        return row

    async def released_many(self, refs: Iterable[tuple[str, int]]) -> list[SkillVersion]:
        wanted = sorted(set(refs))
        if not wanted:
            return []
        stmt = (
            select(SkillVersion)
            .join(Skill, Skill.uuid == SkillVersion.skill_uuid)
            .where(
                tuple_(Skill.slug, SkillVersion.version).in_(wanted),
                SkillVersion.status.in_(RUNTIME_VISIBLE),
            )
            .order_by(Skill.slug, SkillVersion.version)
        )
        return list(await self.session.scalars(stmt))

    async def pending_of(self, skill: Skill) -> UUID | None:
        return await self.session.scalar(
            select(SkillVersion.uuid).where(
                SkillVersion.skill_uuid == skill.uuid,
                SkillVersion.status == VersionStatus.PENDING_REVIEW,
            )
        )

    async def same_content(self, skill: Skill, content_hash: str) -> int | None:
        return await self.session.scalar(
            select(SkillVersion.version).where(
                SkillVersion.skill_uuid == skill.uuid,
                SkillVersion.content_hash == content_hash,
                SkillVersion.status.in_(RUNTIME_VISIBLE),
            )
        )

    async def max_version(self, skill: Skill) -> int:
        current = await self.session.scalar(
            select(func.max(SkillVersion.version)).where(SkillVersion.skill_uuid == skill.uuid)
        )
        return int(current or 0)

    async def versions(
        self, skill: Skill | None = None, *, runtime: bool = False
    ) -> list[SkillVersion]:
        stmt = select(SkillVersion).order_by(SkillVersion.created_at, SkillVersion.id)
        if skill is not None:
            stmt = stmt.where(SkillVersion.skill_uuid == skill.uuid)
        if runtime:
            stmt = stmt.where(SkillVersion.status.in_(RUNTIME_VISIBLE))
        return list(await self.session.scalars(stmt))

    async def latest_released(self) -> list[SkillVersion]:
        return list(
            await self.session.scalars(
                select(SkillVersion)
                .options(_SUMMARY)
                .where(SkillVersion.version.is_not(None))
                .distinct(SkillVersion.skill_uuid)
                .order_by(SkillVersion.skill_uuid, SkillVersion.version.desc())
            )
        )

    async def pending_uploads(self) -> list[SkillVersion]:
        return list(
            await self.session.scalars(
                select(SkillVersion)
                .options(_SUMMARY)
                .where(SkillVersion.status == VersionStatus.PENDING_REVIEW)
            )
        )

    async def skills_uploaded_by(self, user: str) -> set[UUID]:
        return set(
            await self.session.scalars(
                select(SkillVersion.skill_uuid).where(SkillVersion.uploaded_by == user).distinct()
            )
        )

    async def numbers_by_slug(self, *, source: str) -> dict[str, list[int]]:
        rows = await self.session.execute(
            select(Skill.slug, SkillVersion.version)
            .outerjoin(
                SkillVersion,
                (SkillVersion.skill_uuid == Skill.uuid) & SkillVersion.version.is_not(None),
            )
            .where(Skill.source == source)
            .order_by(Skill.slug, SkillVersion.version)
        )
        out: dict[str, list[int]] = {}
        for slug, version in rows:
            numbers = out.setdefault(slug, [])
            if version is not None:
                numbers.append(version)
        return out

    async def revoked(self) -> list[SkillVersion]:
        return list(
            await self.session.scalars(
                select(SkillVersion).where(SkillVersion.status == VersionStatus.REVOKED)
            )
        )

    async def published_descriptions(self, except_skill: Skill | None) -> dict[str, str]:
        stmt = (
            select(SkillVersion)
            .where(SkillVersion.status == VersionStatus.PUBLISHED)
            .order_by(SkillVersion.version)
        )
        if except_skill is not None:
            stmt = stmt.where(SkillVersion.skill_uuid != except_skill.uuid)
        return {r.slug: r.description for r in await self.session.scalars(stmt)}
