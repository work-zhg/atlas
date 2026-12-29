"""通知渠道的语言；通知、告警、失败原因另存一份能换语言的（agent-platform/doc/design/i18n-design.html）

Revision ID: a0006
Revises: a0005
Create Date: 2026-12-29
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "a0006"
down_revision: str | Sequence[str] | None = "a0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_COLUMNS = (
    ("mon_alert", "name_text"),
    ("mon_alert", "summary_text"),
    ("mon_channel", "last_error_text"),
    ("mon_config_version", "summary_text"),
    ("mon_message", "title_text"),
    ("mon_message", "body_text"),
    ("mon_message", "error_text"),
    ("mon_metric", "error_text"),
    ("mon_release", "reason_text"),
)


def upgrade() -> None:
    op.add_column(
        "mon_channel",
        sa.Column("locale", sa.Text(), nullable=False, server_default=sa.text("'zh-CN'")),
    )
    for table, column in _COLUMNS:
        op.add_column(table, sa.Column(column, JSONB(), nullable=True))


def downgrade() -> None:
    for table, column in _COLUMNS:
        op.drop_column(table, column)
    op.drop_column("mon_channel", "locale")
