from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, TypedDict

from atlas_base import utcnow
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from .db.models import Credential, User
from .errors import Invalid
from .i18n import t
from .states import PersonStatus, Status

__all__ = [
    "ACCOUNT_RE",
    "EMAIL_RE",
    "PHONE_RE",
    "UNSET",
    "GrantedOut",
    "Page",
    "advisory_lock",
    "person_status",
    "require_text",
    "violated",
]

ACCOUNT_RE = re.compile(r"^[a-z0-9._]{3,32}$")
EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
PHONE_RE = re.compile(r"^1\d{10}$")


class _Unset:
    def __repr__(self) -> str:
        return "UNSET"


UNSET: Any = _Unset()


@dataclass
class Page:
    page: int = 1
    size: int = 20
    max_size: int = 200

    @property
    def offset(self) -> int:
        return (max(self.page, 1) - 1) * self.limit

    @property
    def limit(self) -> int:
        return min(max(self.size, 1), self.max_size)


class GrantedOut(TypedDict):
    """加授权的结果：新加了几条、改了几条已有的。"""

    added: int
    updated: int


def require_text(value: str | None, field: str, label: str, max_len: int) -> str:
    v = (value or "").strip()
    if not v:
        raise Invalid("VALIDATION_FAILED", t("form.required", label=label), field=field)
    if len(v) > max_len:
        raise Invalid(
            "VALIDATION_FAILED",
            t("form.tooLong", label=label, max_len=max_len),
            field=field,
        )
    return v


def person_status(user: User, cred: Credential | None) -> PersonStatus:
    if user.status == Status.DISABLED:
        return PersonStatus.DISABLED
    if cred is not None and cred.locked_until is not None and cred.locked_until > utcnow():
        return PersonStatus.LOCKED
    if user.activated_at is None and not user.is_digital:
        return PersonStatus.PENDING
    return PersonStatus.ACTIVE


def violated(exc: IntegrityError, constraint: str) -> bool:
    return constraint in str(exc.orig)


async def advisory_lock(session: AsyncSession, key: str) -> None:
    await session.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": key})
