from __future__ import annotations

from collections.abc import Iterable, Sequence
from typing import Any, Literal, NotRequired, TypedDict
from uuid import UUID

from atlas_base import iso
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import DataTypeAcl, Dept, User
from ..states import AclSource, Status, SubjectType, UserType
from .level import GrantLevel, grant_level

__all__ = [
    "AclOut",
    "AclSubjectType",
    "GrantSourceOut",
    "acl_views",
    "dept_names",
    "describe",
    "sources",
]

type AclSubjectType = Literal["USER", "DEPT"]
type GrantScope = Literal["data", "data_type"]


class GrantSourceOut(TypedDict):
    """有效级别从哪来。"""

    type: AclSubjectType
    level: GrantLevel
    scope: GrantScope
    dept: NotRequired[str | None]
    include_sub: NotRequired[bool]


class AclSubjectOut(TypedDict):
    type: AclSubjectType
    id: str
    name: str
    account: NotRequired[str]
    status: NotRequired[Status]
    user_type: NotRequired[UserType]


class AclOut(TypedDict):
    """一条授权。"""

    id: str
    permission: GrantLevel
    subject: AclSubjectOut
    include_sub: bool
    source: AclSource
    granted_at: str


async def dept_names(session: AsyncSession, hits: Iterable[Any]) -> dict[UUID, str]:
    ids = {a.dept_uuid for a in hits if a.dept_uuid is not None}
    if not ids:
        return {}
    rows = await session.execute(select(Dept.uuid, Dept.name).where(Dept.uuid.in_(ids)))
    return dict(rows.tuples().all())


def describe(hits: Iterable[Any], names: dict[UUID, str]) -> list[GrantSourceOut]:
    out: list[GrantSourceOut] = []
    for a in hits:
        scope: GrantScope = "data_type" if isinstance(a, DataTypeAcl) else "data"
        if a.subject_type == SubjectType.USER:
            out.append({"type": "USER", "level": grant_level(a.level), "scope": scope})
        else:
            out.append(
                {
                    "type": "DEPT",
                    "dept": names.get(a.dept_uuid),
                    "include_sub": a.include_sub,
                    "level": grant_level(a.level),
                    "scope": scope,
                }
            )
    return out


async def sources(session: AsyncSession, hits: Sequence[Any]) -> list[GrantSourceOut]:
    return describe(hits, await dept_names(session, hits))


async def acl_views(session: AsyncSession, rows: Sequence[Any]) -> list[AclOut]:
    users = {
        u.uuid: u
        for u in await session.scalars(
            select(User).where(User.uuid.in_({a.user_uuid for a in rows if a.user_uuid}))
        )
    }
    depts = {
        d.uuid: d
        for d in await session.scalars(
            select(Dept).where(Dept.uuid.in_({a.dept_uuid for a in rows if a.dept_uuid}))
        )
    }
    out: list[AclOut] = []
    for a in rows:
        subject: AclSubjectOut
        if a.subject_type == SubjectType.USER:
            u = users[a.user_uuid]
            subject = {
                "type": "USER",
                "id": str(u.uuid),
                "account": u.account,
                "name": u.name,
                "status": Status(u.status),
                "user_type": UserType(u.user_type),
            }
        else:
            d = depts[a.dept_uuid]
            subject = {"type": "DEPT", "id": str(d.uuid), "name": d.name}
        out.append(
            {
                "id": str(a.uuid),
                "permission": grant_level(a.level),
                "subject": subject,
                "include_sub": a.include_sub,
                "source": AclSource(getattr(a, "source", AclSource.MANUAL)),
                "granted_at": iso(a.granted_at),
            }
        )
    return out
