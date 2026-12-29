"""失败原因另存一份能换语言的（agent-platform/doc/design/i18n-design.html）

Revision ID: m0004
Revises: m0003
Create Date: 2026-12-29
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "m0004"
down_revision: str | Sequence[str] | None = "m0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_COLUMNS = (
    ("msg_bot", "reason_text"),
    ("msg_inbound", "error_text"),
    ("msg_delivery", "error_text"),
    ("msg_send", "error_text"),
    ("msg_live", "error_text"),
    ("msg_recipient", "error_text"),
    ("msg_match", "error_text"),
)


def upgrade() -> None:
    for table, column in _COLUMNS:
        op.add_column(table, sa.Column(column, JSONB(), nullable=True))


def downgrade() -> None:
    for table, column in _COLUMNS:
        op.drop_column(table, column)
