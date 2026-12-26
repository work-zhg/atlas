"""机器人会话记下正在流式输出的那条消息：bot_conversation.live

Revision ID: 0065_bot_live
Revises: 0064_reminders
Create Date: 2026-12-26

    live   当前这条的编号、第几条、已输出多少字；没有在输出时为空

回退：删掉这一列，正在输出的那条停在原处，回答另发一条。
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from atlas_agent.db.migration_types import JSON_COL

revision: str = "0065_bot_live"
down_revision: str | Sequence[str] | None = "0064_reminders"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("bot_conversation", sa.Column("live", JSON_COL, nullable=True))


def downgrade() -> None:
    op.drop_column("bot_conversation", "live")
