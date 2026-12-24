"""删掉 run_file：建表以来没有代码写过它

Revision ID: 0061_drop_run_file
Revises: 0060_feedback_reason_codes
Create Date: 2026-12-24

智能体产出的文件在工作区（对象存储）里，不进数据库。

回退：建回一张空表（列和 0047 之后的一样）。
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from atlas_agent.db.migration_types import TS_COL, UUID_COL, now_default

revision: str = "0061_drop_run_file"
down_revision: str | Sequence[str] | None = "0060_feedback_reason_codes"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_table("run_file")


def downgrade() -> None:
    op.create_table(
        "run_file",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("run_file_uuid", UUID_COL, nullable=False),
        sa.Column("tenant_uuid", UUID_COL, nullable=False),
        sa.Column("thread_uuid", UUID_COL, nullable=False),
        sa.Column("run_uuid", UUID_COL, nullable=False),
        sa.Column("path", sa.String(512), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("digest", sa.String(64), nullable=False),
        sa.Column("content", sa.LargeBinary(), nullable=False),
        sa.Column("created_at", TS_COL, server_default=now_default(), nullable=False),
        sa.UniqueConstraint("run_file_uuid", name="uk_run_file_uuid"),
    )
    op.create_index("ix_run_file_tenant_uuid", "run_file", ["tenant_uuid"])
    op.create_index(
        "ix_run_file_thread", "run_file", ["thread_uuid", "path", sa.text("created_at DESC")]
    )
