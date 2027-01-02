"""给技能、MCP 工具和服务说明测试描述

Revision ID: 0069_descriptions
Revises: 0068_loaded_capabilities
Create Date: 2027-01-02

    description_subject    被测的对象：一个技能、一个工具或一个服务的说明
    description_question   它的测试问题，跟着对象走，换了描述接着用
    description_test       一段描述考一遍的结果，和系统写的建议

回退：删掉三张表；测过的结果和改过的问题都没了，下次打开页面重新测。技能和工具的描述不受影响。
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from atlas_agent.db.migration_types import JSON_COL, TS_COL, UUID_COL, now_default

revision: str = "0069_descriptions"
down_revision: str | Sequence[str] | None = "0068_loaded_capabilities"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLES = ("description_subject", "description_question", "description_test")


def _pk() -> sa.Column:
    return sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True)


def _tail() -> list[sa.Column]:
    return [
        sa.Column("created_at", TS_COL, server_default=now_default(), nullable=False),
        sa.Column("updated_at", TS_COL, server_default=now_default(), nullable=False),
        sa.Column("tenant_uuid", UUID_COL, nullable=False),
    ]


def upgrade() -> None:
    op.create_table(
        "description_subject",
        _pk(),
        sa.Column("subject_uuid", UUID_COL, nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("target", sa.String(200), nullable=False),
        sa.Column("grp", sa.String(100), nullable=False),
        sa.Column("current_hash", sa.String(64), nullable=True),
        *_tail(),
        sa.PrimaryKeyConstraint("id", name="pk_description_subject"),
        sa.UniqueConstraint("subject_uuid", name="uk_description_subject_uuid"),
        sa.UniqueConstraint("tenant_uuid", "kind", "target", name="uk_description_subject_target"),
    )
    op.create_index("ix_description_subject_grp", "description_subject", ["tenant_uuid", "grp"])

    op.create_table(
        "description_question",
        _pk(),
        sa.Column("question_uuid", UUID_COL, nullable=False),
        sa.Column("subject_uuid", UUID_COL, nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("should_use", sa.Boolean(), nullable=False),
        sa.Column("origin", sa.String(16), nullable=False),
        *_tail(),
        sa.PrimaryKeyConstraint("id", name="pk_description_question"),
        sa.UniqueConstraint("question_uuid", name="uk_description_question_uuid"),
    )
    op.create_index("ix_description_question_subject", "description_question", ["subject_uuid"])

    op.create_table(
        "description_test",
        _pk(),
        sa.Column("test_uuid", UUID_COL, nullable=False),
        sa.Column("subject_uuid", UUID_COL, nullable=False),
        sa.Column("description_hash", sa.String(64), nullable=False),
        sa.Column("material", JSON_COL, nullable=False),
        sa.Column("state", sa.String(16), server_default="queued", nullable=False),
        sa.Column("problem", sa.String(32), nullable=True),
        sa.Column("answers", JSON_COL, nullable=False),
        sa.Column("suggestion", sa.Text(), nullable=True),
        sa.Column("suggestion_state", sa.String(16), server_default="none", nullable=False),
        sa.Column("suggestion_answers", JSON_COL, nullable=False),
        sa.Column("claimed_at", TS_COL, nullable=True),
        *_tail(),
        sa.PrimaryKeyConstraint("id", name="pk_description_test"),
        sa.UniqueConstraint("test_uuid", name="uk_description_test_uuid"),
        sa.UniqueConstraint("subject_uuid", "description_hash", name="uk_description_test_hash"),
    )
    op.create_index(
        "ix_description_test_open",
        "description_test",
        ["updated_at"],
        postgresql_where=sa.text("state IN ('queued', 'running') OR suggestion_state = 'wanted'"),
    )
    for table in _TABLES:
        op.create_index(f"ix_{table}_tenant_uuid", table, ["tenant_uuid"])


def downgrade() -> None:
    for table in reversed(_TABLES):
        op.drop_table(table)
