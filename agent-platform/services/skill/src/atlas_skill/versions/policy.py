from __future__ import annotations

from dataclasses import dataclass

from ..db.models import Skill
from ..errors import Conflict, Forbidden, Invalid
from ..i18n import t

__all__ = ["ReviewPolicy"]

UPLOAD_SOURCES = ("tenant", "imported")


@dataclass(frozen=True)
class ReviewPolicy:
    allow_self_review: bool = False

    def check_source(self, source: str, origin_url: str | None) -> None:
        if source == "builtin":
            raise Invalid(t("policy.builtin"))
        if source not in UPLOAD_SOURCES:
            raise Invalid(t("policy.unknownSource", source=repr(source)))
        if source == "imported" and not origin_url:
            raise Invalid(t("policy.originNeeded"))

    def check_new_version(self, skill: Skill, source: str) -> None:
        if skill.source == "market":
            raise Conflict(t("policy.fromMarket", slug=skill.slug))
        if skill.source != source:
            raise Conflict(
                t("policy.otherSource", slug=skill.slug, source=skill.source, given=source)
            )

    def check_reviewer(self, reviewer: str, uploader: str) -> None:
        if reviewer == uploader and not self.allow_self_review:
            raise Forbidden(t("policy.fourEyes"))
