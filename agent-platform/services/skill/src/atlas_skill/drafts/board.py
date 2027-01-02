from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from ..access.control import SKILL_REVIEW, SKILL_UPLOAD, Principal
from ..check.report import CheckReport
from ..check.scanner import body_of
from ..check.targets import MANUAL
from ..db.models import SkillVersion
from ..errors import NotFound
from ..i18n import t
from ..schemas import (
    DescriptionSourceOut,
    DraftBrief,
    DraftOut,
    SkillSummaryOut,
    SkillVersionSummary,
)
from ..store.objects import SkillStorage
from ..store.store import SkillStore
from ..versions.repository import SkillRepository
from .reports import DraftReports
from .rules import FIXED, DraftRules
from .stage import DraftStage

__all__ = ["SkillBoard"]


@dataclass
class SkillBoard:
    session: AsyncSession
    storage: SkillStorage
    who: Principal

    def __post_init__(self) -> None:
        self.repo = SkillRepository(self.session)
        self.reports = DraftReports(self.session)

    async def skills(self) -> list[SkillSummaryOut]:
        latest = {v.skill_uuid: v for v in await self.repo.latest_released()}
        uploaded = await self.repo.skills_uploaded_by(self.who.user)
        drafts = await self._briefs(set(latest))
        return [
            SkillSummaryOut(
                slug=s.slug,
                source=s.source,  # type: ignore[arg-type]
                latest=_summary(latest.get(s.uuid)),
                draft=drafts.get(s.uuid),
                mine=s.source not in FIXED
                and (s.created_by == self.who.user or s.uuid in uploaded),
                editable=DraftRules.can_change(s, self.who),
                created_by=s.created_by,
            )
            for s in await self.repo.skills()
            if s.uuid in latest or s.uuid in drafts
        ]

    async def _briefs(self, released: set[UUID]) -> dict[UUID, DraftBrief]:
        if not self.who.has_any(SKILL_UPLOAD, SKILL_REVIEW):
            return {}
        drafts = await self.repo.drafts()
        seen = {d.uuid for d in drafts if DraftRules.can_see(d, self.who)}
        reports = await self.reports.of_many([d for d in drafts if d.uuid in seen])
        listed = [
            d
            for d in drafts
            if d.uuid in seen or d.skill_uuid in released or self.who.has_any(SKILL_REVIEW)
        ]
        return {d.skill_uuid: self._brief(d, reports.get(d.uuid)) for d in listed}

    def _brief(self, draft: SkillVersion, report: CheckReport | None) -> DraftBrief:
        brief = DraftBrief(
            by=draft.uploaded_by,
            mine=DraftRules.owns(draft, self.who),
            updated_at=draft.updated_at,
        )
        if report is None:
            return brief
        return brief.model_copy(
            update={
                "stage": DraftStage.of(draft, report).value,
                "description": draft.description,
                "risks": sorted({p.finding.item.value for p in report.risks}),
                "risk_count": len(report.risks),
                "unfinished": [u.item.value for u in report.unfinished],
                "reason": draft.submit_reason,
                "submitted_at": draft.submitted_at,
                "reviewed_by": draft.reviewed_by,
                "review_note": draft.review_note,
            }
        )

    async def draft(self, draft: SkillVersion) -> DraftOut:
        report = await self.reports.of(draft)
        in_use = await self.repo.in_use(draft.skill)
        return DraftOut(
            slug=draft.slug,
            stage=DraftStage.of(draft, report).value,
            origin=draft.origin,  # type: ignore[arg-type]
            description=draft.description,
            files=draft.files,  # type: ignore[arg-type]
            uploaded_by=draft.uploaded_by,
            updated_at=draft.updated_at,
            mine=DraftRules.owns(draft, self.who),
            in_use=in_use.version if in_use is not None else None,
            reason=draft.submit_reason,
            submitted_at=draft.submitted_at,
            reviewed_by=draft.reviewed_by,
            reviewed_at=draft.reviewed_at,
            review_note=draft.review_note,
            checked=report.done,
            to_check=len(report.targets),
            check=report.out(),
        )

    async def description_source(self, slug: str) -> DescriptionSourceOut:
        skill = await self.repo.skill(slug)
        draft = await self.repo.draft_of(skill) if skill is not None else None
        mine = draft if draft is not None and DraftRules.owns(draft, self.who) else None
        row = mine or (await self.repo.in_use(skill) if skill is not None else None)
        if skill is None or row is None:
            raise NotFound(t("skill.notFound", slug=slug))
        manual = await SkillStore(self.storage).read(row.storage_key, MANUAL)
        return DescriptionSourceOut(
            slug=slug,
            description=row.description,
            draft=row is mine,
            manual=body_of(manual.decode("utf-8", errors="replace")),
            files=[f["path"] for f in row.files if f["path"] != MANUAL],
            editable=DraftRules.can_change(skill, self.who) and (draft is None or row is mine),
        )


def _summary(row: SkillVersion | None) -> SkillVersionSummary | None:
    if row is None:
        return None
    return SkillVersionSummary(
        id=row.uuid,
        version=row.version or 0,
        status=row.status,  # type: ignore[arg-type]
        description=row.description,
        has_scripts=row.has_scripts,
        published_at=row.published_at,
    )
