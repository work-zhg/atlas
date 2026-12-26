"""智能体的主动提醒：reminder、reminder_setting

Revision ID: 0064_reminders
Revises: 0063_bots
Create Date: 2026-12-26

    reminder           一处等待、一次结束各一行：发没发、没发是为什么，按 subject_uuid 去重
    reminder_setting   每个人收哪几类，没有行就是都收
    ix_run_finished    按结束时间找刚结束的运行

回退：删掉两张表和索引，不影响对话。
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from atlas_agent.db.migration_types import TS_COL, UUID_COL, now_default

revision: str = "0064_reminders"
down_revision: str | Sequence[str] | None = "0063_bots"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _pk() -> sa.Column:
    return sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True)


def _stamps() -> list[sa.Column]:
    return [
        sa.Column("created_at", TS_COL, server_default=now_default(), nullable=False),
        sa.Column("updated_at", TS_COL, server_default=now_default(), nullable=False),
    ]


def upgrade() -> None:
    op.create_table(
        "reminder",
        _pk(),
        sa.Column("reminder_uuid", UUID_COL, nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("subject_uuid", UUID_COL, nullable=False),
        sa.Column("run_uuid", UUID_COL, nullable=False),
        sa.Column("thread_uuid", UUID_COL, nullable=False),
        sa.Column("user_uuid", UUID_COL, nullable=False),
        sa.Column("status", sa.String(16), server_default="pending", nullable=False),
        sa.Column("reason", sa.String(16), nullable=True),
        sa.Column("attempts", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("next_at", TS_COL, nullable=True),
        sa.Column("lease_until", TS_COL, nullable=True),
        *_stamps(),
        sa.Column("tenant_uuid", UUID_COL, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_reminder"),
        sa.UniqueConstraint("reminder_uuid", name="uk_reminder_uuid"),
        sa.UniqueConstraint("subject_uuid", name="uk_reminder_subject"),
    )
    op.create_index("ix_reminder_tenant_uuid", "reminder", ["tenant_uuid"])
    op.create_index("ix_reminder_next", "reminder", ["next_at"])
    op.create_index("ix_reminder_lease", "reminder", ["lease_until"])
    op.create_index("ix_reminder_created", "reminder", ["created_at"])
    op.create_table(
        "reminder_setting",
        _pk(),
        sa.Column("user_uuid", UUID_COL, nullable=False),
        sa.Column("waiting", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("ended", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        *_stamps(),
        sa.Column("tenant_uuid", UUID_COL, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_reminder_setting"),
        sa.UniqueConstraint("tenant_uuid", "user_uuid", name="uk_reminder_setting_user"),
    )
    op.create_index("ix_reminder_setting_tenant_uuid", "reminder_setting", ["tenant_uuid"])
    op.create_index("ix_run_finished", "run", ["finished_at"])


def downgrade() -> None:
    op.drop_index("ix_run_finished", table_name="run")
    op.drop_table("reminder_setting")
    op.drop_table("reminder")
