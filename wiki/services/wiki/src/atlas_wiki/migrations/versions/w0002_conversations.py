"""记下每段对话改过什么

Revision ID: w0002
Revises: w0001
Create Date: 2026-12-29

    wk_conversation_project   一段对话准备修改过哪些项目，提交记录看到了哪一次
    wk_conversation_change    一段对话改出来的一次提交：改了哪些文件、有没有被撤销

提交在 Git 仓库里，这里只是从提交说明整理出来的一份，对话页不用每次去翻提交记录。
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "w0002"
down_revision: str | Sequence[str] | None = "w0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TS = sa.DateTime(timezone=True)


def _table(name: str, *cols: sa.Column) -> None:
    op.create_table(
        name,
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("tenant_uuid", sa.Uuid(), nullable=False),
        sa.Column("thread_uuid", sa.Uuid(), nullable=False),
        sa.Column("project_uuid", sa.Uuid(), nullable=False),
        *cols,
        sa.Column("updated_at", _TS, nullable=False),
        sa.PrimaryKeyConstraint("id", name=f"pk_{name}"),
    )
    op.create_index(f"ix_{name}_tenant_uuid", name, ["tenant_uuid"])
    op.create_index(f"ix_{name}_project", name, ["project_uuid"])


def upgrade() -> None:
    _table(
        "wk_conversation_project",
        sa.Column("seen_commit", sa.String(64), nullable=True),
        sa.Column("prepared_at", _TS, nullable=False),
    )
    op.create_index(
        "uk_wk_conversation_project",
        "wk_conversation_project",
        ["thread_uuid", "project_uuid"],
        unique=True,
    )

    _table(
        "wk_conversation_change",
        sa.Column("commit_id", sa.String(64), nullable=False),
        sa.Column("at", _TS, nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("author", sa.Text(), nullable=False),
        sa.Column("edited_by", sa.Text(), nullable=True),
        sa.Column("source", sa.Text(), nullable=True),
        sa.Column("reverts", sa.String(64), nullable=True),
        sa.Column("undone_by", sa.String(64), nullable=True),
        sa.Column("restored_by", sa.String(64), nullable=True),
        sa.Column("files", JSONB(), nullable=False),
        sa.Column("total", sa.Integer(), nullable=False),
    )
    op.create_index(
        "uk_wk_conversation_change",
        "wk_conversation_change",
        ["thread_uuid", "project_uuid", "commit_id"],
        unique=True,
    )


def downgrade() -> None:
    op.drop_table("wk_conversation_change")
    op.drop_table("wk_conversation_project")
