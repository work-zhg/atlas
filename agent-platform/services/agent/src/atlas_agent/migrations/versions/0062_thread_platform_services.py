"""会话附带的平台服务：thread.platform_services

Revision ID: 0062_thread_platform_services
Revises: 0061_drop_run_file
Create Date: 2026-12-25

业务应用（TeamFlow）建会话时说这个会话要带哪些平台登记的 MCP 服务，它们的工具每轮自动装上，
不用在每个智能体上配。已有的会话为空 = 没有附带。

回退：删掉这一列。
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from atlas_agent.db.migration_types import JSON_COL_NULLABLE

revision: str = "0062_thread_platform_services"
down_revision: str | Sequence[str] | None = "0061_drop_run_file"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("thread", sa.Column("platform_services", JSON_COL_NULLABLE, nullable=True))


def downgrade() -> None:
    op.drop_column("thread", "platform_services")
