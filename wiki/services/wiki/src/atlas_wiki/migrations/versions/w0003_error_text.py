"""项目、成员没做成的原因另存一份能换语言的（agent-platform/doc/design/i18n-design.html）

Revision ID: w0003
Revises: w0002
Create Date: 2026-12-29
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "w0003"
down_revision: str | Sequence[str] | None = "w0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLES = ("wk_project", "wk_synced_member")


def upgrade() -> None:
    for table in _TABLES:
        op.add_column(table, sa.Column("error_text", JSONB(), nullable=True))


def downgrade() -> None:
    for table in _TABLES:
        op.drop_column(table, "error_text")
