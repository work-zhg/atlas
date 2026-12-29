from __future__ import annotations

from collections.abc import Iterable, Sequence
from typing import Any
from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import Dept, User
from ..errors import Invalid
from ..i18n import t
from ..states import SubjectType

__all__ = ["Subject", "check_subjects", "on_subjects"]


type Subject = tuple[str, UUID]


def on_subjects(model: Any, subjects: Iterable[Subject]) -> Any:
    items = list(subjects)
    return or_(
        model.user_uuid.in_({sid for st, sid in items if st == "user"}),
        model.dept_uuid.in_({sid for st, sid in items if st == "dept"}),
    )


async def check_subjects(session: AsyncSession, subjects: Sequence[Subject]) -> list[str]:
    if any(st not in SubjectType for st, _ in subjects):
        raise Invalid("VALIDATION_FAILED", t("grant.subjectTypeInvalid"))
    names: dict[Subject, str] = {}
    for kind, model, missing in (
        ("user", User, t("user.notFound")),
        ("dept", Dept, t("dept.notFound")),
    ):
        ids = {sid for st, sid in subjects if st == kind}
        if not ids:
            continue
        rows = await session.execute(select(model.uuid, model.name).where(model.uuid.in_(ids)))
        names |= {(kind, uid): name for uid, name in rows}
        if not all((kind, i) in names for i in ids):
            raise Invalid("SUBJECT_NOT_FOUND", missing)
    return [names[s] for s in subjects]
