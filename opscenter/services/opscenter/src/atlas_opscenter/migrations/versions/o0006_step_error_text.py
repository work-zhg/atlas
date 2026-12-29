"""步骤的失败原因另存一份能换语言的（agent-platform/doc/design/i18n-design.html）

Revision ID: o0006_step_error_text
Revises: o0005_tenant_setup
Create Date: 2026-12-29
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "o0006_step_error_text"
down_revision: str | Sequence[str] | None = "o0005_tenant_setup"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "ops_operation_step", sa.Column("last_error_text", postgresql.JSONB(), nullable=True)
    )


def downgrade() -> None:
    op.drop_column("ops_operation_step", "last_error_text")
