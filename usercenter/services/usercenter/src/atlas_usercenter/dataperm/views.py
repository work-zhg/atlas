"""数据授权 → 给接口的样子。"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import DataTypeAcl, Dept, User
from ..states import SubjectType
from .level import level_name

__all__ = ["acl_views", "dept_names", "describe", "sources"]


async def dept_names(session: AsyncSession, hits: Iterable[Any]) -> dict[UUID, str]:
    ids = {a.dept_uuid for a in hits if a.dept_uuid is not None}
    if not ids:
        return {}
    rows = await session.execute(select(Dept.uuid, Dept.name).where(Dept.uuid.in_(ids)))
    return dict(rows.tuples().all())


def describe(hits: Iterable[Any], names: dict[UUID, str]) -> list[dict[str, Any]]:
    """授权来源。scope：data = 授给这条数据；data_type = 授给它所属编码下的全部数据。"""
    out = []
    for a in hits:
        scope = "data_type" if isinstance(a, DataTypeAcl) else "data"
        if a.subject_type == SubjectType.USER:
            out.append({"type": "USER", "level": level_name(a.level), "scope": scope})
        else:
            out.append(
                {
                    "type": "DEPT",
                    "dept": names.get(a.dept_uuid),
                    "include_sub": a.include_sub,
                    "level": level_name(a.level),
                    "scope": scope,
                }
            )
    return out


async def sources(session: AsyncSession, hits: Sequence[Any]) -> list[dict[str, Any]]:
    return describe(hits, await dept_names(session, hits))


async def acl_views(session: AsyncSession, rows: Sequence[Any]) -> list[dict[str, Any]]:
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
    out = []
    for a in rows:
        if a.subject_type == SubjectType.USER:
            u = users[a.user_uuid]  # type: ignore[index]
            subject = {
                "type": "USER",
                "id": str(u.uuid),
                "account": u.account,
                "name": u.name,
                "status": u.status,
                # 数字员工（Agent）：共享面板据此标出、提示「等于共享给它的所有使用者」
                "user_type": u.user_type,
            }
        else:
            d = depts[a.dept_uuid]  # type: ignore[index]
            subject = {"type": "DEPT", "id": str(d.uuid), "name": d.name}
        out.append(
            {
                "id": str(a.uuid),
                "permission": level_name(a.level),
                "subject": subject,
                "include_sub": a.include_sub,
                # 编码级授权只在管理台维护，没有 api 来源
                "source": getattr(a, "source", "manual"),
                "granted_at": a.granted_at.isoformat(),
            }
        )
    return out
