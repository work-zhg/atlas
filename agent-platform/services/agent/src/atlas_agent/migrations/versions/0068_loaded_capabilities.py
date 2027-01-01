"""对话记住自动加载了哪些技能和工具

Revision ID: 0068_loaded_capabilities
Revises: 0067_scheduled_tasks
Create Date: 2027-01-01

    thread_context.loaded   这段对话自动加载的技能（版本、是否直接放正文）和 MCP 工具，空 = 没加载过

回退：删掉这一列；对话里已经加载的会按下一个问题重新挑选。
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from atlas_agent.db.migration_types import JSON_COL_NULLABLE

revision: str = "0068_loaded_capabilities"
down_revision: str | Sequence[str] | None = "0067_scheduled_tasks"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("thread_context", sa.Column("loaded", JSON_COL_NULLABLE, nullable=True))


def downgrade() -> None:
    op.drop_column("thread_context", "loaded")
