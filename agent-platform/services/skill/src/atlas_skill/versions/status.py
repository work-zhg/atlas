from __future__ import annotations

from enum import StrEnum

__all__ = ["VersionStatus"]


class VersionStatus(StrEnum):
    PENDING_REVIEW = "pending_review"
    REJECTED = "rejected"
    PUBLISHED = "published"
    DISABLED = "disabled"
    REVOKED = "revoked"

    @classmethod
    def runtime_visible(cls) -> tuple[VersionStatus, ...]:
        return (cls.PUBLISHED, cls.DISABLED, cls.REVOKED)
