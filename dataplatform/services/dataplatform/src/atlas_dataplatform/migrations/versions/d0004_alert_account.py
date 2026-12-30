"""每个企业多一个告警专用的只读账号，记下登记给监控告警没有
（agent-platform/doc/design/monitoring-tenant-design.html）

Revision ID: d0004
Revises: d0003
Create Date: 2026-12-30

已经开好的企业这一列是空的，对账任务（dataplatform.outlets）会补上账号。
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d0004"
down_revision: str | Sequence[str] | None = "d0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "dp_outlet", sa.Column("alert_registered_at", sa.DateTime(timezone=True), nullable=True)
    )


def downgrade() -> None:
    op.drop_column("dp_outlet", "alert_registered_at")
