"""通知渠道直接记选用的机器人；按平台登记机器人的表不再使用，下一版删除。

Revision ID: a0004
Revises: a0003
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a0004"
down_revision: str | Sequence[str] | None = "a0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("mon_channel", sa.Column("bot_uuid", sa.Uuid(), nullable=True))
    op.execute(
        "UPDATE mon_channel SET bot_uuid = m.bot_uuid FROM mon_messenger m "
        "WHERE mon_channel.kind = 'person' AND m.channel = mon_channel.platform"
    )


def downgrade() -> None:
    op.drop_column("mon_channel", "bot_uuid")
