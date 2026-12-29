"""实例连不上的原因另存一份能换语言的（agent-platform/doc/design/i18n-design.html）

Revision ID: r0004
Revises: r0003
Create Date: 2026-12-29
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "r0004"
down_revision: str | Sequence[str] | None = "r0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("cr_instance", sa.Column("health_reason_text", JSONB(), nullable=True))


def downgrade() -> None:
    op.drop_column("cr_instance", "health_reason_text")
