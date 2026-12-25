"""通知渠道多一种「个人」：经消息服务的机器人发给选中的员工。

Revision ID: a0003
Revises: a0002
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "a0003"
down_revision: str | Sequence[str] | None = "a0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("mon_channel", sa.Column("platform", sa.Text(), nullable=True))
    op.add_column(
        "mon_channel",
        sa.Column("people", JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
    )
    op.add_column(
        "mon_message",
        sa.Column("round", sa.Integer(), nullable=False, server_default=sa.text("0")),
    )
    op.create_table(
        "mon_messenger",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("bot_uuid", sa.Uuid(), nullable=False),
        sa.Column("channel", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_mon_messenger"),
        sa.UniqueConstraint("bot_uuid", name="uq_mon_messenger_bot_uuid"),
        sa.UniqueConstraint("channel", name="uq_mon_messenger_channel"),
    )


def downgrade() -> None:
    op.drop_table("mon_messenger")
    op.drop_column("mon_message", "round")
    op.drop_column("mon_channel", "people")
    op.drop_column("mon_channel", "platform")
