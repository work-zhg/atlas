from __future__ import annotations

from enum import StrEnum

__all__ = ["CheckState", "DraftOrigin", "VersionStatus"]


class VersionStatus(StrEnum):
    DRAFT = "draft"
    PENDING_REVIEW = "pending_review"
    REJECTED = "rejected"
    PUBLISHED = "published"
    DISABLED = "disabled"
    REVOKED = "revoked"

    @classmethod
    def runtime_visible(cls) -> tuple[VersionStatus, ...]:
        return (cls.PUBLISHED, cls.DISABLED, cls.REVOKED)

    @classmethod
    def unpublished(cls) -> tuple[VersionStatus, ...]:
        return (cls.DRAFT, cls.PENDING_REVIEW)


class CheckState(StrEnum):
    PENDING = "pending"
    DONE = "done"


class DraftOrigin(StrEnum):
    UPLOAD = "upload"
    DESCRIPTION = "description"
