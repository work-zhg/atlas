from __future__ import annotations

from collections.abc import Sequence
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from ..check.report import CheckReport
from ..check.results import CheckResults
from ..check.targets import Target
from ..db.models import SkillVersion
from ..versions.status import DraftOrigin
from .approvals import Approvals

__all__ = ["DraftReports", "targets_of"]


def targets_of(draft: SkillVersion) -> list[Target]:
    if draft.origin == DraftOrigin.DESCRIPTION:
        return [Target.description(draft.description)]
    return Target.package(draft.files)


class DraftReports:
    def __init__(self, session: AsyncSession) -> None:
        self._results = CheckResults(session)
        self._approvals = Approvals(session)

    async def of(self, draft: SkillVersion) -> CheckReport:
        return (await self.of_many([draft]))[draft.uuid]

    async def of_many(self, drafts: Sequence[SkillVersion]) -> dict[UUID, CheckReport]:
        targets = {d.uuid: targets_of(d) for d in drafts}
        results = await self._results.of({x.subject for each in targets.values() for x in each})
        granted = await self._approvals.of({d.skill_uuid for d in drafts})
        return {
            d.uuid: CheckReport.of(targets[d.uuid], results, granted[d.skill_uuid]) for d in drafts
        }
