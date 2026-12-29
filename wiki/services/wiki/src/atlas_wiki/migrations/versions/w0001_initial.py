"""Wiki 的初始表

Revision ID: w0001
Revises:
Create Date: 2026-12-29

    wk_project         项目：名称、公开私有、仓库在哪、创建到哪一步
    wk_role_sync       一个项目的成员同步到哪了，要不要对「全体成员」只读
    wk_synced_member   一个人应该是什么级别、已经写进 Git 的是什么级别
    wk_index           搜索要处理到哪次提交、处理到了哪次
    wk_document        一个文件的文字和切好的词

文件和历史在 Git 仓库，级别在用户中心，这里都不存。不建外键，引用由代码维护；每张表带 tenant_uuid。
设计见 c4-model/wiki/design-wiki.html。
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR

revision: str = "w0001"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TS = sa.DateTime(timezone=True)


def _table(name: str, *cols: sa.Column, unique: str | None = None) -> None:
    constraints: list[sa.SchemaItem] = [sa.PrimaryKeyConstraint("id", name=f"pk_{name}")]
    if unique is not None:
        constraints.append(sa.UniqueConstraint(unique, name=f"uq_{name}_{unique}"))
    op.create_table(
        name,
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("tenant_uuid", sa.Uuid(), nullable=False),
        *cols,
        sa.Column("updated_at", _TS, nullable=False),
        *constraints,
    )
    op.create_index(f"ix_{name}_tenant_uuid", name, ["tenant_uuid"])


def upgrade() -> None:
    _table(
        "wk_project",
        sa.Column("project_uuid", sa.Uuid(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("visibility", sa.String(16), nullable=False),
        sa.Column("origin", sa.String(16), nullable=False),
        sa.Column("adopting", JSONB(none_as_null=True), nullable=True),
        sa.Column("repo_path", sa.Text(), nullable=True),
        sa.Column("default_branch", sa.Text(), nullable=False),
        sa.Column("push_rule", sa.String(16), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("step", sa.String(16), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("last_commit", sa.String(64), nullable=True),
        sa.Column("last_commit_at", _TS, nullable=True),
        sa.Column("archived_at", _TS, nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("created_at", _TS, nullable=False),
        unique="project_uuid",
    )
    op.create_index("ix_wk_project_list", "wk_project", ["tenant_uuid", "archived_at", "name"])

    _table(
        "wk_role_sync",
        sa.Column("project_uuid", sa.Uuid(), nullable=False),
        sa.Column("everyone_wanted", sa.Boolean(), nullable=False),
        sa.Column("everyone_applied", sa.Boolean(), nullable=False),
        sa.Column("one_by_one", sa.Boolean(), nullable=False),
        sa.Column("compared_at", _TS, nullable=True),
        sa.Column("checked_at", _TS, nullable=True),
        unique="project_uuid",
    )
    op.create_index("ix_wk_role_sync_compared", "wk_role_sync", ["compared_at"])
    op.create_index("ix_wk_role_sync_checked", "wk_role_sync", ["checked_at"])

    _table(
        "wk_synced_member",
        sa.Column("project_uuid", sa.Uuid(), nullable=False),
        sa.Column("subject_uid", sa.Uuid(), nullable=False),
        sa.Column("wanted", sa.String(8), nullable=True),
        sa.Column("applied", sa.String(8), nullable=True),
        sa.Column("visitor", sa.Boolean(), nullable=False),
        sa.Column("waiting", sa.Boolean(), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("retry_at", _TS, nullable=True),
    )
    op.create_index(
        "uk_wk_synced_member", "wk_synced_member", ["project_uuid", "subject_uid"], unique=True
    )
    op.create_index("ix_wk_synced_member_retry", "wk_synced_member", ["retry_at"])

    _table(
        "wk_index",
        sa.Column("project_uuid", sa.Uuid(), nullable=False),
        sa.Column("wanted_commit", sa.String(64), nullable=True),
        sa.Column("indexed_commit", sa.String(64), nullable=True),
        sa.Column("moved_at", _TS, nullable=False),
        sa.Column("lease_until", _TS, nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        unique="project_uuid",
    )
    op.create_index(
        "ix_wk_index_behind",
        "wk_index",
        ["updated_at"],
        postgresql_where=sa.text("wanted_commit IS DISTINCT FROM indexed_commit"),
    )

    _table(
        "wk_document",
        sa.Column("project_uuid", sa.Uuid(), nullable=False),
        sa.Column("path", sa.Text(), nullable=False),
        sa.Column("blob_id", sa.String(64), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("size", sa.BigInteger(), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("whole", sa.Boolean(), nullable=False),
        sa.Column("name_terms", TSVECTOR(), nullable=False),
        sa.Column("body_terms", TSVECTOR(), nullable=False),
    )
    op.create_index("uk_wk_document", "wk_document", ["project_uuid", "path"], unique=True)
    op.create_index("ix_wk_document_name", "wk_document", ["name_terms"], postgresql_using="gin")
    op.create_index("ix_wk_document_body", "wk_document", ["body_terms"], postgresql_using="gin")


def downgrade() -> None:
    for name in ("wk_document", "wk_index", "wk_synced_member", "wk_role_sync", "wk_project"):
        op.drop_table(name)
