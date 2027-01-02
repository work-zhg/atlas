from __future__ import annotations

from ..access.control import SKILL_REVIEW, SKILL_UPLOAD, Principal
from ..db.models import Skill, SkillVersion
from ..errors import Conflict
from ..i18n import t
from ..versions.status import VersionStatus

__all__ = ["FIXED", "DraftRules"]


FIXED = {"market": t("draft.fromMarket"), "builtin": t("draft.builtin")}


class DraftRules:
    @staticmethod
    def owns(draft: SkillVersion, who: Principal) -> bool:
        return draft.uploaded_by == who.user

    @classmethod
    def can_see(cls, draft: SkillVersion, who: Principal) -> bool:
        reviewing = draft.status == VersionStatus.PENDING_REVIEW and who.has_any(SKILL_REVIEW)
        return cls.owns(draft, who) or reviewing

    @classmethod
    def can_drop(cls, draft: SkillVersion, who: Principal) -> bool:
        return cls.owns(draft, who) or who.has_any(SKILL_REVIEW)

    @staticmethod
    def can_change(skill: Skill, who: Principal) -> bool:
        return skill.source not in FIXED and who.has_any(SKILL_UPLOAD, SKILL_REVIEW)

    @staticmethod
    def check_source(skill: Skill) -> None:
        why = FIXED.get(skill.source)
        if why is not None:
            raise Conflict(why.fill(slug=skill.slug))
