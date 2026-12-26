"""流式输出的消息（msg_live）、消息底部的按钮、机器人的可选设置。

Revision ID: m0003
Revises: m0002
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "m0003"
down_revision: str | Sequence[str] | None = "m0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TS = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "msg_live",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("live_uuid", sa.Uuid(), nullable=False),
        sa.Column("system", sa.String(64), nullable=False),
        sa.Column("client_id", sa.String(200), nullable=False),
        sa.Column("bot_uuid", sa.Uuid(), nullable=False),
        sa.Column("chat_uuid", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("tenant_uuid", sa.Uuid(), nullable=False),
        sa.Column("created_at", _TS, nullable=False),
        sa.Column("updated_at", _TS, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_msg_live"),
        sa.UniqueConstraint("live_uuid", name="uq_msg_live_live_uuid"),
        sa.CheckConstraint(
            "status IN ('new','open','closed','failed')", name=op.f("ck_msg_live_status_enum")
        ),
    )
    op.create_index("ix_msg_live_tenant_uuid", "msg_live", ["tenant_uuid"])
    op.create_index(
        "uk_msg_live_client", "msg_live", ["tenant_uuid", "system", "client_id"], unique=True
    )
    op.add_column("msg_outbound", sa.Column("live_uuid", sa.Uuid(), nullable=True))
    op.add_column("msg_send", sa.Column("button", JSONB(none_as_null=True), nullable=True))
    op.add_column(
        "msg_bot",
        sa.Column("options", JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
    )
    op.alter_column("msg_bot", "options", server_default=None)


def downgrade() -> None:
    op.drop_column("msg_bot", "options")
    op.drop_column("msg_send", "button")
    op.drop_column("msg_outbound", "live_uuid")
    op.drop_table("msg_live")
