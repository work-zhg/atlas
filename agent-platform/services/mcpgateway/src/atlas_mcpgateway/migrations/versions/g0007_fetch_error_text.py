"""上游工具没拉成的原因另存一份能换语言的（agent-platform/doc/design/i18n-design.html）

Revision ID: g0007
Revises: g0006
Create Date: 2026-12-29
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "g0007"
down_revision: str | Sequence[str] | None = "g0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLES = ("mcp_service", "mcp_platform_service")


def upgrade() -> None:
    for table in _TABLES:
        op.add_column(table, sa.Column("fetch_error_text", JSONB(), nullable=True))


def downgrade() -> None:
    for table in _TABLES:
        op.drop_column(table, "fetch_error_text")
