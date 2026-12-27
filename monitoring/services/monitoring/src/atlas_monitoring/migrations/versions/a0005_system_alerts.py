"""通知渠道可以接收系统告警：记下渠道收哪些级别、告警有没有被 Alertmanager 压住。

Revision ID: a0005
Revises: a0004
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a0005"
down_revision: str | Sequence[str] | None = "a0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "mon_channel",
        sa.Column("system_alerts", sa.Text(), nullable=False, server_default=sa.text("'none'")),
    )
    op.add_column(
        "mon_alert",
        sa.Column("suppressed", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )
    op.alter_column("mon_message", "config_uuid", existing_type=sa.Uuid(), nullable=True)
    op.execute(
        "UPDATE mon_alert SET recovery_told = true WHERE kind = 'base' AND ended_at IS NOT NULL"
    )


def downgrade() -> None:
    op.execute("DELETE FROM mon_message WHERE config_uuid IS NULL")
    op.alter_column("mon_message", "config_uuid", existing_type=sa.Uuid(), nullable=False)
    op.drop_column("mon_alert", "suppressed")
    op.drop_column("mon_channel", "system_alerts")
