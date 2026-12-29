"""app_tenant_setup.note_text：初始化说明按看的人的语言显示（docs/guides/backend.md「多语言」）

Revision ID: 0005_setup_note_text
Revises: 0004_job_report
Create Date: 2026-12-29
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from atlas_appconfig.db import JSONType

revision: str = "0005_setup_note_text"
down_revision: str | Sequence[str] | None = "0004_job_report"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("app_tenant_setup", sa.Column("note_text", JSONType, nullable=True))


def downgrade() -> None:
    op.drop_column("app_tenant_setup", "note_text")
