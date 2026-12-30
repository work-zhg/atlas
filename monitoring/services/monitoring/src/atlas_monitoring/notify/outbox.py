from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from contextlib import AbstractContextManager, nullcontext
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

from atlas_base import dump_text
from sqlalchemy import select, update

from ..configs import Message
from ..db.session import Sessions
from ..i18n import t
from .message_row import MessageColumns, MessageStatus
from .senders import SendFailed

__all__ = ["BACKOFF", "Outbox"]

logger = logging.getLogger(__name__)

BACKOFF = [timedelta(minutes=m) for m in (0.5, 1, 2, 5, 10, 15, 30, 60, 60, 60, 60, 60, 60, 60, 60)]
LEASE = timedelta(minutes=5)
ASK_AGAIN = timedelta(seconds=30)
BATCH = 20


class Outbox[M: MessageColumns]:
    def __init__(
        self,
        sessions: Sessions,
        message: type[M],
        channel: type[Any],
        send: Callable[[Any, Message, str], Awaitable[None]],
        *,
        clock: Callable[[], datetime],
        parallel: int = 1,
    ) -> None:
        self._sessions = sessions
        self._message = message
        self._channel = channel
        self._deliver_to = send
        self._clock = clock
        self._gate = asyncio.Semaphore(parallel)

    def _everyone(self) -> AbstractContextManager[Any]:
        return nullcontext()

    def _within(self, row: M) -> AbstractContextManager[Any]:
        return nullcontext()

    async def deliver(self) -> int:
        now = self._clock()
        model, channel = self._message, self._channel
        with self._everyone():
            async with self._sessions() as s, s.begin():
                rows = await s.scalars(
                    select(model)
                    .where(model.status == MessageStatus.WAITING.value, model.next_try_at <= now)
                    .order_by(model.next_try_at, model.id)
                    .limit(BATCH)
                    .with_for_update(skip_locked=True)
                )
                claimed = [*rows]
                for row in claimed:
                    row.next_try_at = now + LEASE
                wanted = {row.channel_uuid for row in claimed}
                channels = {
                    c.channel_uuid: c
                    for c in await s.scalars(
                        select(channel).where(channel.channel_uuid.in_(wanted))
                    )
                }
        # 逐个：每条消息发给各自的群或邮箱，没有批量的接口；同时发几条由 parallel 限着
        async with asyncio.TaskGroup() as group:
            for row in claimed:
                group.create_task(self._one(row, channels.get(row.channel_uuid)))
        return len(claimed)

    async def _one(self, row: M, channel: Any) -> None:
        async with self._gate:
            with self._within(row):
                await self._send(row, channel)

    async def _send(self, row: M, channel: Any) -> None:
        error: str | None = None
        partial, final, refused = False, False, False
        if channel is None:
            error = t("delivery.channelGone")
        else:
            try:
                key = f"{row.message_uuid}:{row.round}"
                await self._deliver_to(channel, Message(row.heading, row.words), key)
            except SendFailed as exc:
                if exc.pending:
                    await self._ask_later(row, exc.reason)
                    return
                error, partial, final = exc.reason, exc.partial, exc.final
                refused = exc.refused
            except Exception:
                logger.exception("通知 %s 没发出去", row.message_uuid)
                error = t("system.internal")
        now = self._clock()
        attempts = row.attempts + 1
        status, again = MessageStatus.SENT, now
        if partial:
            status = MessageStatus.PARTIAL
        elif error is not None:
            left = channel is not None and not final and attempts <= len(BACKOFF)
            status = MessageStatus.WAITING if left else MessageStatus.FAILED
            again = now + BACKOFF[attempts - 1] if left else now
        out = status in (MessageStatus.SENT, MessageStatus.PARTIAL)
        model, box = self._message, self._channel
        async with self._sessions() as s, s.begin():
            await s.execute(
                update(model)
                .where(model.message_uuid == row.message_uuid)
                .values(
                    status=status.value,
                    attempts=attempts,
                    round=model.round + (1 if refused else 0),
                    next_try_at=again,
                    error=error,
                    error_text=dump_text(error),
                    sent_at=now if out else None,
                    updated_at=now,
                )
            )
            if channel is not None:
                failed = {"last_error": error, "last_error_text": dump_text(error)}
                told = {"failures": 0, "last_sent_at": now, **failed}
                missed = {"failures": box.failures + 1, **failed}
                await s.execute(
                    update(box)
                    .where(box.channel_uuid == channel.channel_uuid)
                    .values(updated_at=now, **(told if out else missed))
                )
        if error is not None:
            logger.warning("通知 %s 没发成：%s", row.message_uuid, error)

    async def _ask_later(self, row: M, reason: str) -> None:
        now = self._clock()
        model = self._message
        async with self._sessions() as s, s.begin():
            await s.execute(
                update(model)
                .where(model.message_uuid == row.message_uuid)
                .values(
                    next_try_at=now + ASK_AGAIN,
                    error=reason,
                    error_text=dump_text(reason),
                    updated_at=now,
                )
            )

    async def retry(self, message_uuid: UUID) -> bool:
        model = self._message
        async with self._sessions() as s, s.begin():
            row = await s.scalar(
                select(model)
                .where(
                    model.message_uuid == message_uuid,
                    model.status == MessageStatus.FAILED.value,
                )
                .with_for_update()
            )
            if row is None:
                return False
            row.status, row.attempts = MessageStatus.WAITING.value, 0
            row.round += 1
            row.next_try_at = self._clock()
            return True
