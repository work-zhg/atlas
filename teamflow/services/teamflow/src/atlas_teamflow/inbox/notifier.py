"""Notifier：按流程事件生成站内通知、推到渠道（定时任务，每个副本都跑）。

一轮：锁住游标行（锁不到就跳过，别的副本在推）→ 按全局 id 读游标之后的一批事件 → 按 data.to
给每个人写站内通知（一个人一条流程只留一条，改成最新的状态）、推进游标 → 提交后，按团队开的渠道和
个人绑定的账号推送。

★ 这批事件跨租户，在系统范围里一起处理：流程、节点、渠道各查一次，通知一条语句写完（带上各自的
  租户），和这批有几条事件、几个收件人无关。
★ 事件和状态在同一个事务里写，通知器按 id 往后读就不会漏；推送失败只记日志，不挡站内通知。
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from uuid import UUID

from atlas_tenancy import SystemReason, TenantScope
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ..process.models import Process, ProcessEvent
from .channels import NotifyChannel
from .models import ChannelBinding
from .repository import InboxRepository, Notice

__all__ = ["Notifier", "describe"]

log = logging.getLogger("atlas_teamflow.inbox")
CURSOR = "notifier"


def describe(ev: ProcessEvent, proc: Process, node: str) -> tuple[str, str] | None:
    """事件 → (通知文字, 前端链接)。不需要通知的事件返回 None。

    ★ 只通知要这个人处理的事：等你评审、被退回、退回后要重做。「某一步开始了」「流程完成了」
      这类动态不进通知，在流程的「记录」里看（TeamFlow 走查 2026-12-16 #6）：动态一多，
      真正要处理的就被淹没了，铃铛上的数字也没了意义。
    """
    head = f"F-{proc.no} {proc.title}"
    link = f"/flows/{proc.uuid}" + (f"/n/{ev.node_id}" if ev.node_id else "")
    if ev.type == "review.opened":
        stage = "准入" if ev.data.get("stage") == "admit" else "准出"
        return f"{head} · 「{node}」等你{stage}评审", link
    if ev.type == "node.returned":
        comment = str(ev.data.get("comment") or "")[:80]
        return f"{head} · 「{node}」被退回，请按意见修改：{comment}", link
    if ev.type == "node.started" and (rnd := ev.data.get("round") or 1) > 1:
        return f"{head} · 「{node}」评审没通过，开始第 {rnd} 轮", link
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
        """处理一批；返回这批处理了几条事件。"""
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
        # 推送是外部调用：提交、还了数据库连接之后再做
        # 逐个：每个人收到的内容不同，各发各的；一个发不出去不挡别的
        for channel, account, notice in accounts:
            try:
                await self.channels[channel].send(account, notice.text, notice.link)
            except Exception as exc:
                log.warning("推送到 %s 失败：%s", channel, exc)
        return len(events)

    async def _notices(self, repo: InboxRepository, events: Sequence[ProcessEvent]) -> list[Notice]:
        """这批事件要给谁发什么。同一个人、同一条流程有几条的，只留最新的。"""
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
                    ev.tenant_uuid, uid, proc.uuid, proc.team_uuid, ev.id, text[:300], link[:300]
                )
        return list(out.values())

    async def _accounts(
        self, repo: InboxRepository, notices: Sequence[Notice]
    ) -> list[tuple[str, str, Notice]]:
        """要推到哪些账号：团队开了的渠道 ∩ 这个人绑了的 → [(渠道, 账号, 通知)]。"""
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
