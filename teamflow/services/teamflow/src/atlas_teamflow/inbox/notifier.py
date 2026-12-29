from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from uuid import UUID

from atlas_tenancy import SystemReason, TenantScope
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ..i18n import t
from ..process.models import Process, ProcessEvent
from .channels import NotifyChannel
from .models import ChannelBinding
from .repository import InboxRepository, Notice

__all__ = ["Notifier", "describe"]

log = logging.getLogger("atlas_teamflow.inbox")
CURSOR = "notifier"


def describe(ev: ProcessEvent, proc: Process, node: str) -> tuple[str, str] | None:
    said = _said(ev, node)
    if said is None:
        return None
    link = f"/flows/{proc.uuid}" + (f"/n/{ev.node_id}" if ev.node_id else "")
    return t("notice.about", no=proc.no, title=proc.title, said=said), link


def _said(ev: ProcessEvent, node: str) -> str | None:
    if ev.type == "review.opened":
        if ev.data.get("stage") == "admit":
            return t("notice.entryReview", node=node)
        return t("notice.exitReview", node=node)
    if ev.type == "node.returned":
        comment = str(ev.data.get("comment") or "")[:80]
        return t("notice.returned", node=node, comment=comment)
    if ev.type == "node.started" and (rnd := ev.data.get("round") or 1) > 1:
        return t("notice.nextRound", node=node, nth=rnd)
    return None


class Notifier:
    def __init__(
        self,
        sessions: Callable[[], async_sessionmaker[AsyncSession]],
        channels: dict[str, NotifyChannel] | None = None,
        *,
        batch: int = 200,
    ) -> None:
        self._sessions = sessions
        self.channels = channels or {}
        self.batch = batch

    async def run(self) -> int:
        with TenantScope.system(SystemReason.SWEEP):
            async with self._sessions()() as s:
                repo = InboxRepository(s)
                cursor = await repo.lock_cursor(CURSOR)
                if cursor is None:
                    return 0
                events = await repo.events_after(cursor.last_event_id, self.batch)
                if not events:
                    return 0
                notices = await self._notices(repo, events)
                await repo.add_notifications(notices)
                accounts = await self._accounts(repo, notices)
                cursor.last_event_id = events[-1].id
                await s.commit()
        # 逐个：每个人收到的内容不同，各发各的；一个发不出去不挡别的
        for channel, account, notice in accounts:
            try:
                await self.channels[channel].send(account, notice.text, notice.link)
            except Exception as exc:
                log.warning("推送到 %s 失败：%s", channel, exc)
        return len(events)

    async def _notices(self, repo: InboxRepository, events: Sequence[ProcessEvent]) -> list[Notice]:
        ids = {e.process_uuid for e in events}
        procs = await repo.processes(ids)
        names = await repo.node_names(ids)
        out: dict[tuple[UUID, UUID], Notice] = {}
        for ev in events:
            proc = procs.get(ev.process_uuid)
            if proc is None:
                continue
            try:
                got = describe(ev, proc, names.get((proc.uuid, ev.node_id or ""), ev.node_id or ""))
                to = [UUID(u) for u in ev.data.get("to") or []]
            except Exception:
                log.exception("事件 %s 的通知失败，跳过", ev.id)
                continue
            if got is None:
                continue
            text, link = got
            for uid in to:
                out[(uid, proc.uuid)] = Notice(
                    ev.tenant_uuid, uid, proc.uuid, proc.team_uuid, ev.id, text, link[:300]
                )
        return list(out.values())

    async def _accounts(
        self, repo: InboxRepository, notices: Sequence[Notice]
    ) -> list[tuple[str, str, Notice]]:
        if not self.channels or not notices:
            return []
        teams = await repo.channels({n.team_uuid for n in notices})
        enabled = {
            t.team_uuid: {c for c, on in (("wecom", t.wecom), ("dingtalk", t.dingtalk)) if on}
            for t in teams.values()
        }
        bound: dict[UUID, list[ChannelBinding]] = {}
        for b in await repo.bindings({n.uid for n in notices}, self.channels):
            bound.setdefault(b.uid, []).append(b)
        return [
            (b.channel, b.account, n)
            for n in notices
            for b in bound.get(n.uid, [])
            if b.channel in enabled.get(n.team_uuid, set())
        ]
