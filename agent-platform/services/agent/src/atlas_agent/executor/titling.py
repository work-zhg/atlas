from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING
from uuid import UUID

from atlas_base import localize, utcnow
from atlas_engine.contracts.events import EventFactory, EventType

from ..redisx import shared_events_redis
from ..repositories.event_archive import EventArchive
from ..repositories.run_record import RunRecordRepository
from ..repositories.thread import ThreadRepository
from ..services.title import TitleService
from ..stream.relay import EventRelay

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

    from ..providers.llm.model_builder import ModelBuilder
    from ..settings import Settings

__all__ = ["TitleWriter", "Untitled"]

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Untitled:
    run_id: UUID
    thread_id: UUID
    stream_thread_id: UUID
    question: str
    answer: str


class TitleWriter:
    def __init__(
        self,
        sessionmaker: async_sessionmaker[AsyncSession],
        settings: Settings,
        build_model: ModelBuilder,
    ) -> None:
        self._sessionmaker = sessionmaker
        self._settings = settings
        self._titles = TitleService(settings, build_model)

    async def write(self, item: Untitled) -> None:
        try:
            await self._write(item)
        except Exception:
            logger.warning("会话 %s 的标题没写成，下次答完再写", item.thread_id, exc_info=True)

    async def _write(self, item: Untitled) -> None:
        title = await self._titles.generate(item.question, item.answer)
        relay = EventRelay(shared_events_redis(), ttl_s=self._settings.run_events_ttl_s)
        async with self._sessionmaker() as session:
            kept = await ThreadRepository(session).set_generated_title(
                item.thread_id, title=localize(title["title"]), degraded=bool(title["degraded"])
            )
            if not kept:
                return
            archive = EventArchive(session)
            seq = await RunRecordRepository(session).next_seq(item.run_id)
            event = EventFactory(item.run_id, utcnow, start_seq=seq - 1).make(
                EventType.TITLE_GENERATED, title
            )
            floor = await archive.thread_seq_floor(item.stream_thread_id)
            event = event.stamped(await relay.next_thread_seq(item.stream_thread_id, floor=floor))
            await archive.archive_events([event], thread_id=item.stream_thread_id)
            await session.commit()
        await relay.emit(event, thread_id=item.stream_thread_id)
