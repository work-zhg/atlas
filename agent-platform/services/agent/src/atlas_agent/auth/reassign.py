from __future__ import annotations

from typing import Any
from uuid import UUID

from atlas_servicekit import affected
from sqlalchemy import or_, select, update

from ..db.models import Run, Thread
from ..db.session import get_sessionmaker

__all__ = ["reassign_threads"]


async def reassign_threads(mapping: dict[str, str]) -> dict[str, Any]:
    out = {"threads": 0, "runs": 0, "missing": 0}
    async with get_sessionmaker()() as session:
        # 逐个：一次性的改归属命令，每个会话改成各自的人
        for raw_thread, raw_user in mapping.items():
            thread_id, user_id = UUID(str(raw_thread)), UUID(str(raw_user))
            ids = [
                thread_id,
                *await session.scalars(
                    select(Thread.thread_uuid).where(Thread.parent_thread_uuid == thread_id)
                ),
            ]
            changed = await session.execute(
                update(Thread).where(Thread.thread_uuid.in_(ids)).values(created_by_uuid=user_id)
            )
            if not affected(changed):
                out["missing"] += 1
                continue
            out["threads"] += affected(changed)
            unowned = or_(Run.created_by_uuid.is_(None), Run.auth_uid.is_(None))
            runs = await session.execute(
                update(Run)
                .where(Run.thread_uuid.in_(ids), unowned)
                .values(created_by_uuid=user_id, auth_uid=user_id)
            )
            out["runs"] += affected(runs)
        await session.commit()
    return out
