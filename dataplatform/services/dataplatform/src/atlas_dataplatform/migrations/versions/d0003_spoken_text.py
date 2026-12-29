"""失败原因、检查结果、告警另存一份能换语言的（agent-platform/doc/design/i18n-design.html）

Revision ID: d0003
Revises: d0002
Create Date: 2026-12-29
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "d0003"
down_revision: str | Sequence[str] | None = "d0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_COLUMNS = (
    ("dp_run", "error_text"),
    ("dp_run_attempt", "error_text"),
    ("dp_check_result", "message_text"),
    ("dp_alert", "message_text"),
    ("dp_source", "status_reason_text"),
)


def upgrade() -> None:
    for table, column in _COLUMNS:
        op.add_column(table, sa.Column(column, JSONB(), nullable=True))


def downgrade() -> None:
    for table, column in _COLUMNS:
        op.drop_column(table, column)
