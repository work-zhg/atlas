"""InboxService：待办与通知的唯一入口（c4-model/teamflow/code-inbox.html）。

等你        现算：评审名单里有我、我还没表态的评审（数字员工的提问、审批在节点页对话里以卡片出现，
            不进这里）
站内通知    通知器按流程事件生成（notifier.py）；这里列、标已读
渠道        团队开哪些渠道（团队 Owner），个人绑定哪个账号（本人）；两者都有才推
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from atlas_base import InvalidCursor, decode_cursor, encode_cursor
from sqlalchemy.ext.asyncio import AsyncSession

from ..errors import Invalid
from ..process.models import ReviewStage
from ..process.service import ProcessService
from .models import CHANNELS, ChannelBinding, Notification, TeamChannel
from .repository import InboxRepository

__all__ = ["InboxService", "NotificationPage", "Todo"]


@dataclass(frozen=True)
class Todo:
    kind: ReviewStage
    process_uuid: UUID
    process_no: int
    process_title: str
    project_uuid: UUID
    team_uuid: UUID
    node_id: str
    node_name: str
    since: datetime


@dataclass(frozen=True)
class NotificationPage:
    items: list[Notification]
    #: 还有就给：下一页带上它
    next_cursor: str | None


class InboxService:
    def __init__(self, session: AsyncSession, process: ProcessService) -> None:
        self.repo = InboxRepository(session)
        self.process = process

    async def todos(self, uid: UUID, *, project_uuid: UUID | None = None) -> list[Todo]:
        out = []
        for proc, node, rr in await self.process.open_reviews_for(uid, project_uuid=project_uuid):
            out.append(
                Todo(
                    kind=rr.stage,
                    process_uuid=proc.uuid,
                    process_no=proc.no,
                    process_title=proc.title,
                    project_uuid=proc.project_uuid,
                    team_uuid=proc.team_uuid,
                    node_id=node.node_id,
                    node_name=node.name,
                    since=rr.created_at,
                )
            )
        return out

    # ───────────────────────────── 站内通知

    async def notifications(
        self, uid: UUID, *, unread_only: bool = False, limit: int = 30, cursor: str | None = None
    ) -> NotificationPage:
        try:
            after = decode_cursor(cursor) if cursor else None
        except InvalidCursor as exc:
            raise Invalid("VALIDATION_FAILED", str(exc)) from exc
        rows = await self.repo.notifications(
            uid, unread_only=unread_only, limit=limit + 1, after=after
        )
        more, rows = len(rows) > limit, rows[:limit]
        return NotificationPage(
            rows, encode_cursor(rows[-1].updated_at, rows[-1].uuid) if more else None
        )

    async def unread(self, uid: UUID) -> int:
        return await self.repo.unread(uid)

    async def mark_read(self, uid: UUID, ids: list[UUID] | None) -> None:
        """ids 为空 = 全部标已读。"""
        await self.repo.mark_read(uid, ids)

    # ───────────────────────────── 渠道

    async def team_channels(self, team_uuid: UUID) -> TeamChannel:
        row = (await self.repo.channels([team_uuid])).get(team_uuid)
        return row or TeamChannel(
            team_uuid=team_uuid, wecom=False, dingtalk=False, email_digest=True
        )

    async def set_team_channels(
        self, team_uuid: UUID, *, wecom: bool, dingtalk: bool, email_digest: bool
    ) -> TeamChannel:
        row = (await self.repo.channels([team_uuid])).get(team_uuid)
        if row is None:
            row = TeamChannel(team_uuid=team_uuid)
            self.repo.add(row)
        row.wecom, row.dingtalk, row.email_digest = wecom, dingtalk, email_digest
        await self.repo.flush()
        return row

    async def bindings(self, uid: UUID) -> list[ChannelBinding]:
        return await self.repo.bindings([uid])

    async def bind(self, uid: UUID, channel: str, account: str) -> ChannelBinding:
        if channel not in CHANNELS:
            raise Invalid("VALIDATION_FAILED", "渠道只能是 wecom、dingtalk、email")
        account = (account or "").strip()
        if not account or len(account) > 128:
            raise Invalid("VALIDATION_FAILED", "账号必填，最多 128 个字符")
        row = next(iter(await self.repo.bindings([uid], [channel])), None)
        if row is None:
            row = ChannelBinding(uid=uid, channel=channel, account=account)
            self.repo.add(row)
        row.account = account
        await self.repo.flush()
        return row

    async def unbind(self, uid: UUID, channel: str) -> None:
        row = next(iter(await self.repo.bindings([uid], [channel])), None)
        if row is not None:
            await self.repo.remove(row)
