"""流程事件：只追加，和状态在同一个事务里写。追溯、实时推送、待办与通知都从这里来。"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any
from uuid import UUID

from atlas_notices import Notices
from sqlalchemy.ext.asyncio import AsyncSession

from ..notices import PROCESS_CHANGED
from .models import Process, ProcessEvent

__all__ = ["EventWriter", "uids"]


class EventWriter:
    def __init__(self, session: AsyncSession, notices: Notices) -> None:
        self._session = session
        self._notices = notices

    def emit(
        self,
        proc: Process,
        type_: str,
        node_id: str | None = None,
        *,
        actor: UUID | None = None,
        **data: Any,
    ) -> None:
        """★ 序号在流程行上递增：调用方要先锁住流程行。"""
        proc.event_seq += 1
        self._session.add(
            ProcessEvent(
                process_uuid=proc.uuid,
                seq=proc.event_seq,
                type=type_,
                node_id=node_id,
                actor=actor,
                data=_jsonable(data),
            )
        )
        self._notices.after_commit(self._session, PROCESS_CHANGED, proc.uuid)


def uids(users: Iterable[UUID]) -> list[str]:
    return [str(u) for u in users]


def _jsonable(value: Any) -> Any:
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, dict):
        return {k: _jsonable(v) for k, v in value.items() if v is not None}
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    return value
