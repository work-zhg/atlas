from __future__ import annotations

from enum import StrEnum

from ..check.report import CheckReport
from ..db.models import SkillVersion
from ..versions.status import CheckState, VersionStatus

__all__ = ["DraftStage"]


class DraftStage(StrEnum):
    CHECKING = "checking"
    RISKY = "risky"
    UNFINISHED = "unfinished"
    READY = "ready"
    IN_REVIEW = "in_review"

    @classmethod
    def of(cls, draft: SkillVersion, report: CheckReport) -> DraftStage:
        if draft.status == VersionStatus.PENDING_REVIEW:
            return cls.IN_REVIEW
        if draft.check_state == CheckState.PENDING or not report.complete:
            return cls.CHECKING
        if report.risks:
            return cls.RISKY
        return cls.UNFINISHED if report.unfinished else cls.READY
