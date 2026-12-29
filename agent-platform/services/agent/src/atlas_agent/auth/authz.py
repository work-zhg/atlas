from __future__ import annotations

from collections.abc import Callable, Coroutine
from typing import Annotated, Any
from uuid import UUID

from atlas_base import Text
from fastapi import Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import Run, Thread
from ..errors import Forbidden, NotFound
from ..i18n import t
from .catalog import AGENT_DATA
from .dependency import calling_app, current_principal
from .principal import LEVEL_RANK, Principal

__all__ = [
    "CallingAppDep",
    "PrincipalDep",
    "ensure_run_owner",
    "ensure_thread_owner",
    "require",
]

PrincipalDep = Annotated[Principal, Depends(current_principal)]
CallingAppDep = Annotated[str, Depends(calling_app)]


def require(*ops: str) -> Callable[..., Coroutine[Any, Any, Principal]]:
    async def _dep(principal: PrincipalDep) -> Principal:
        missing = [op for op in ops if not principal.has(op)]
        if missing:
            raise Forbidden(t("auth.notAllowed"), missing=",".join(missing))
        return principal

    return _dep


_ACCESS_COLUMNS = (Thread.created_by_uuid, Thread.source_app, Thread.owner_kind, Thread.agent_uuid)


async def _can_use(principal: Principal, agent_uuid: UUID) -> bool:
    if principal.has_all_data(AGENT_DATA):
        return True
    if principal.data_check is None:
        return True
    level = await principal.data_check(AGENT_DATA, str(agent_uuid))
    return LEVEL_RANK.get(level, 0) >= LEVEL_RANK["READ"]


async def _check(row: Any, principal: Principal, *, write: bool, missing: Text) -> None:
    if row is None:
        raise NotFound(missing)
    trusted_app = row.source_app is not None and principal.app == row.source_app
    if not trusted_app:
        visible = (
            await _can_use(principal, row.agent_uuid)
            if row.owner_kind == "agent"
            else row.created_by_uuid == principal.uid
        )
        if not visible:
            raise NotFound(missing)
    if write and row.source_app is not None and not trusted_app:
        raise Forbidden(
            t(
                "chat.fromApp",
                source_app=row.source_app,
            )
        )


async def ensure_thread_owner(
    session: AsyncSession, thread_id: UUID, principal: Principal, *, write: bool = False
) -> None:
    row = (
        await session.execute(select(*_ACCESS_COLUMNS).where(Thread.thread_uuid == thread_id))
    ).one_or_none()
    await _check(row, principal, write=write, missing=t("chat.missing"))


async def ensure_run_owner(
    session: AsyncSession, run_id: UUID, principal: Principal, *, write: bool = False
) -> None:
    row = (
        await session.execute(
            select(*_ACCESS_COLUMNS)
            .join(Run, Run.thread_uuid == Thread.thread_uuid)
            .where(Run.run_uuid == run_id)
        )
    ).one_or_none()
    await _check(row, principal, write=write, missing=t("run.missing"))
