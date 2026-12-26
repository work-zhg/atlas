"""消息记录和账号匹配两个页面要用的：投递对应到收到的消息，没匹配上的也记下原因。

Revision ID: m0002
Revises: m0001
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "m0002"
down_revision: str | Sequence[str] | None = "m0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("msg_delivery", sa.Column("inbound_uuid", sa.Uuid(), nullable=True))
    op.create_index("ix_msg_delivery_inbound", "msg_delivery", ["inbound_uuid"])
    op.create_index(
        "ix_msg_inbound_time", "msg_inbound", ["tenant_uuid", "created_at", "inbound_uuid"]
    )
    op.create_index(
        "ix_msg_outbound_time", "msg_outbound", ["tenant_uuid", "created_at", "message_uuid"]
    )
    op.create_index("ix_msg_send_bot", "msg_send", ["bot_uuid", "id"])
    op.alter_column("msg_match", "external_id", existing_type=sa.String(200), nullable=True)
    op.add_column("msg_match", sa.Column("miss", sa.String(16), nullable=True))
    op.add_column("msg_match", sa.Column("error", sa.Text(), nullable=True))
    op.create_check_constraint(
        op.f("ck_msg_match_miss_enum"),
        "msg_match",
        "miss IN ('gone','no_phone','not_found','refused')",
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_msg_match_miss_enum"), "msg_match", type_="check")
    op.execute("DELETE FROM msg_match WHERE external_id IS NULL")
    op.drop_column("msg_match", "error")
    op.drop_column("msg_match", "miss")
    op.alter_column("msg_match", "external_id", existing_type=sa.String(200), nullable=False)
    op.drop_index("ix_msg_send_bot", table_name="msg_send")
    op.drop_index("ix_msg_outbound_time", table_name="msg_outbound")
    op.drop_index("ix_msg_inbound_time", table_name="msg_inbound")
    op.drop_index("ix_msg_delivery_inbound", table_name="msg_delivery")
    op.drop_column("msg_delivery", "inbound_uuid")
