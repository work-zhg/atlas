from __future__ import annotations

from typing import TYPE_CHECKING

from atlas_base import DEFAULT_TIMEZONE
from atlas_engine.contracts.tools import ToolSpec
from sqlalchemy import exists, select

from ..db.models import FIRE_OPEN, TaskFire, Thread
from .notify_me import notify_me_tool
from .propose import propose_task_tool

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

    from ..executor.segment_data import Segment
    from ..settings import Settings

__all__ = ["ScheduleTools"]


class ScheduleTools:
    def __init__(self, sessions: async_sessionmaker[AsyncSession], settings: Settings) -> None:
        self._sessions = sessions
        self._settings = settings

    async def for_segment(self, segment: Segment) -> list[ToolSpec]:
        thread = segment.thread
        if thread.parent_thread_uuid is not None:
            return []
        if thread.scheduled_task_uuid is not None or thread.status == "preview":
            on_duty = await self._on_duty(thread)
            return [notify_me_tool(self._sessions, thread.thread_uuid)] if on_duty else []
        if thread.source_app is not None:
            return []
        return [
            propose_task_tool(
                self._settings,
                agent=thread.agent_uuid,
                device=thread.device_uuid,
                timezone=segment.timezone or DEFAULT_TIMEZONE,
                locale=segment.locale,
            )
        ]

    async def _on_duty(self, thread: Thread) -> bool:
        async with self._sessions() as session:
            found = await session.scalar(
                select(
                    exists().where(
                        TaskFire.thread_uuid == thread.thread_uuid, TaskFire.status.in_(FIRE_OPEN)
                    )
                )
            )
        return bool(found)
