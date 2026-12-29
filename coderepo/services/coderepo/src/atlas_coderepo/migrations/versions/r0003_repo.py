"""别的系统管的仓库：哪个系统、用什么编号、对应哪台实例上的哪个仓库

Revision ID: r0003
Revises: r0002
Create Date: 2026-12-28

· cr_repo：app + app_key 是调用方自己的编号（如 Wiki 的项目编号），一家企业里不重复；
  一个仓库只由一个系统管。remote_id 为空是名字占好了、仓库还没建成，再调一次接着建。
· 回退：只删登记，实例上的仓库不动。
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "r0003"
down_revision: str | Sequence[str] | None = "r0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "cr_repo",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("repo_uuid", sa.Uuid(), nullable=False),
        sa.Column("app", sa.Text(), nullable=False),
        sa.Column("app_key", sa.Text(), nullable=False),
        sa.Column("instance_uuid", sa.Uuid(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("remote_id", sa.Text(), nullable=True),
        sa.Column("path", sa.Text(), nullable=False),
        sa.Column("branch", sa.Text(), nullable=False),
        sa.Column("tenant_uuid", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_cr_repo"),
        sa.UniqueConstraint("repo_uuid", name="uq_cr_repo_repo_uuid"),
    )
    op.create_index("ix_cr_repo_tenant_uuid", "cr_repo", ["tenant_uuid"])
    op.create_index("uk_cr_repo_app_key", "cr_repo", ["tenant_uuid", "app", "app_key"], unique=True)
    op.create_index("uk_cr_repo_path", "cr_repo", ["instance_uuid", "path"], unique=True)
    op.create_index(
        "uk_cr_repo_remote",
        "cr_repo",
        ["instance_uuid", "remote_id"],
        unique=True,
        postgresql_where=sa.text("remote_id IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_table("cr_repo")
