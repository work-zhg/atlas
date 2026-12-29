from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any

from atlas_base import dump_text, utcnow
from atlas_jobs import Job, JobContext, NoParams
from atlas_servicekit import Sessions
from atlas_tenancy import SystemReason, TenantScope
from sqlalchemy import delete, select, update

from .delivery import Delivery
from .i18n import t
from .inbound import Inbound, InboundStatus
from .outbound import Live, Match, Outbound, Recipient, Send, SendStatus
from .settings import MessageSettings

__all__ = ["CleanupJob"]

logger = logging.getLogger(__name__)

BATCH = 2000
INTERRUPTED = t("send.interrupted")


class CleanupJob(Job):
    type = "message.cleanup"
    description = t("job.cleanup")

    def __init__(self, sessions: Sessions, settings: MessageSettings) -> None:
        self._sessions = sessions
        self._settings = settings

    async def execute(self, ctx: JobContext, params: NoParams) -> None:
        now = utcnow()
        s = self._settings
        content = now - timedelta(days=s.raw_days)
        record = now - timedelta(days=s.record_days)
        done: dict[str, int] = {}
        with TenantScope.system(SystemReason.SWEEP):
            async with self._sessions() as session:

                async def run(what: str, stmt: Any) -> None:
                    result = await session.execute(
                        stmt.execution_options(synchronize_session=False)
                    )
                    if result.rowcount:  # type: ignore[attr-defined]
                        done[what] = result.rowcount  # type: ignore[attr-defined]
                    await session.commit()

                await run(
                    "不知道到没到",
                    update(Send)
                    .where(Send.status == SendStatus.SENDING.value, Send.next_try_at < now)
                    .values(
                        status=SendStatus.UNKNOWN.value,
                        error=INTERRUPTED,
                        error_text=dump_text(INTERRUPTED),
                    ),
                )
                await run(
                    "没验证过期",
                    update(Inbound)
                    .where(
                        Inbound.status == InboundStatus.UNVERIFIED.value,
                        Inbound.created_at < now - timedelta(hours=s.hold_hours),
                    )
                    .values(status=InboundStatus.EXPIRED.value, raw=None),
                )
                await run(
                    "清空收到的正文",
                    update(Inbound)
                    .where(Inbound.created_at < content, Inbound.raw.is_not(None))
                    .values(raw=None),
                )
                await run(
                    "清空投递的正文",
                    update(Delivery)
                    .where(Delivery.created_at < content, Delivery.body.is_not(None))
                    .values(body=None),
                )
                await run(
                    "清空发出的正文",
                    update(Send)
                    .where(Send.created_at < content, Send.body.is_not(None))
                    .values(body=None, button=None),
                )
                for model in (Recipient, Send, Outbound, Live, Delivery, Inbound, Match):
                    old = select(model.id).where(model.created_at < record).limit(BATCH)
                    await run(f"删除 {model.__tablename__}", delete(model).where(model.id.in_(old)))
        if done:
            logger.info("收发记录清理：%s", "，".join(f"{k} {v}" for k, v in done.items()))
