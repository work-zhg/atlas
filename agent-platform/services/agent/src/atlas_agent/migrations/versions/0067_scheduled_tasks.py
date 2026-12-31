"""智能体的定时任务和站内通知

Revision ID: 0067_scheduled_tasks
Revises: 0066_languages
Create Date: 2026-12-31

    scheduled_task          定时任务：谁、用哪个智能体、做什么、什么时候、怎么通知
    scheduled_task_fire     到点一次一行：跑了没有、为什么没跑、对应哪段对话
    scheduled_task_told     已经通知过的事，按任务和标识去重
    notification            站内通知
    notification_delivery   一条通知发到一个渠道，发到哪一步
    thread.scheduled_task_uuid                         这段对话是哪个定时任务开的，空 = 普通对话
    reminder_setting.default_channels、quiet_hours     新任务默认勾的渠道、免打扰时段，空 = 没设过

回退：删掉五张表和三列；定时任务开的对话会当成普通对话出现在「最近对话」里。
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from atlas_agent.db.migration_types import (
    JSON_COL,
    JSON_COL_NULLABLE,
    TS_COL,
    UUID_COL,
    now_default,
)

revision: str = "0067_scheduled_tasks"
down_revision: str | Sequence[str] | None = "0066_languages"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _pk() -> sa.Column:
    return sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True)


def _tail() -> list[sa.Column]:
    return [
        sa.Column("created_at", TS_COL, server_default=now_default(), nullable=False),
        sa.Column("updated_at", TS_COL, server_default=now_default(), nullable=False),
        sa.Column("tenant_uuid", UUID_COL, nullable=False),
    ]


def _count(name: str) -> sa.Column:
    return sa.Column(name, sa.Integer(), server_default=sa.text("0"), nullable=False)


def upgrade() -> None:
    op.create_table(
        "scheduled_task",
        _pk(),
        sa.Column("task_uuid", UUID_COL, nullable=False),
        sa.Column("user_uuid", UUID_COL, nullable=False),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("agent_uuid", UUID_COL, nullable=False),
        sa.Column("device_uuid", UUID_COL, nullable=True),
        sa.Column("workspace_dir", sa.String(512), nullable=False),
        sa.Column("instructions", sa.Text(), nullable=False),
        sa.Column("model", sa.String(128), nullable=True),
        sa.Column("approval_mode", sa.String(16), nullable=True),
        sa.Column("time_rule", JSON_COL, nullable=False),
        sa.Column("timezone", sa.String(64), nullable=False),
        sa.Column("notice", JSON_COL, nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("paused_because", sa.String(16), nullable=True),
        sa.Column("next_at", TS_COL, nullable=True),
        sa.Column("failed_notice_uuid", UUID_COL, nullable=True),
        *_tail(),
        sa.PrimaryKeyConstraint("id", name="pk_scheduled_task"),
        sa.UniqueConstraint("task_uuid", name="uk_scheduled_task_uuid"),
    )
    op.create_index("ix_scheduled_task_tenant_uuid", "scheduled_task", ["tenant_uuid"])
    op.create_index(
        "ix_scheduled_task_next",
        "scheduled_task",
        ["next_at"],
        postgresql_where=sa.text("next_at IS NOT NULL"),
    )
    op.create_index("ix_scheduled_task_user", "scheduled_task", ["tenant_uuid", "user_uuid", "id"])

    op.create_table(
        "scheduled_task_fire",
        _pk(),
        sa.Column("fire_uuid", UUID_COL, nullable=False),
        sa.Column("task_uuid", UUID_COL, nullable=True),
        sa.Column("user_uuid", UUID_COL, nullable=False),
        sa.Column("trigger", sa.String(16), nullable=False),
        sa.Column("due_at", TS_COL, nullable=False),
        _count("merged"),
        sa.Column("status", sa.String(16), server_default="pending", nullable=False),
        sa.Column("reason", sa.String(32), nullable=True),
        sa.Column("thread_uuid", UUID_COL, nullable=True),
        sa.Column("run_uuid", UUID_COL, nullable=True),
        _count("notified"),
        _count("attempts"),
        sa.Column("next_at", TS_COL, nullable=True),
        sa.Column("lease_until", TS_COL, nullable=True),
        sa.Column("finished_at", TS_COL, nullable=True),
        *_tail(),
        sa.PrimaryKeyConstraint("id", name="pk_scheduled_task_fire"),
        sa.UniqueConstraint("fire_uuid", name="uk_task_fire_uuid"),
        sa.UniqueConstraint("task_uuid", "due_at", name="uk_task_fire_due"),
        sa.UniqueConstraint("thread_uuid", name="uk_task_fire_thread"),
    )
    op.create_index("ix_scheduled_task_fire_tenant_uuid", "scheduled_task_fire", ["tenant_uuid"])
    op.create_index(
        "uk_task_fire_open",
        "scheduled_task_fire",
        ["task_uuid"],
        unique=True,
        postgresql_where=sa.text("status IN ('pending','running','waiting')"),
    )
    op.create_index(
        "ix_task_fire_next",
        "scheduled_task_fire",
        ["next_at"],
        postgresql_where=sa.text("next_at IS NOT NULL"),
    )
    op.create_index("ix_task_fire_task", "scheduled_task_fire", ["task_uuid", "id"])
    op.create_index("ix_task_fire_created", "scheduled_task_fire", ["created_at"])

    op.create_table(
        "scheduled_task_told",
        _pk(),
        sa.Column("task_uuid", UUID_COL, nullable=False),
        sa.Column("key", sa.String(200), nullable=False),
        sa.Column("last_seen_at", TS_COL, nullable=False),
        *_tail(),
        sa.PrimaryKeyConstraint("id", name="pk_scheduled_task_told"),
        sa.UniqueConstraint("task_uuid", "key", name="uk_task_told_key"),
    )
    op.create_index("ix_scheduled_task_told_tenant_uuid", "scheduled_task_told", ["tenant_uuid"])
    op.create_index("ix_task_told_seen", "scheduled_task_told", ["last_seen_at"])

    op.create_table(
        "notification",
        _pk(),
        sa.Column("notification_uuid", UUID_COL, nullable=False),
        sa.Column("user_uuid", UUID_COL, nullable=False),
        sa.Column("agent_uuid", UUID_COL, nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("items", JSON_COL, nullable=False),
        sa.Column("source_uuid", UUID_COL, nullable=True),
        sa.Column("thread_uuid", UUID_COL, nullable=True),
        sa.Column("link", sa.String(200), nullable=True),
        sa.Column("subject_uuid", UUID_COL, nullable=True),
        sa.Column("sent_at", TS_COL, nullable=True),
        sa.Column("read_at", TS_COL, nullable=True),
        sa.Column("settled_at", TS_COL, nullable=True),
        *_tail(),
        sa.PrimaryKeyConstraint("id", name="pk_notification"),
        sa.UniqueConstraint("notification_uuid", name="uk_notification_uuid"),
        sa.UniqueConstraint("subject_uuid", name="uk_notification_subject"),
    )
    op.create_index("ix_notification_tenant_uuid", "notification", ["tenant_uuid"])
    op.create_index(
        "uk_notification_open",
        "notification",
        ["source_uuid"],
        unique=True,
        postgresql_where=sa.text("sent_at IS NULL"),
    )
    op.create_index("ix_notification_source", "notification", ["source_uuid"])
    op.create_index("ix_notification_user", "notification", ["tenant_uuid", "user_uuid", "id"])
    op.create_index("ix_notification_created", "notification", ["created_at"])

    op.create_table(
        "notification_delivery",
        _pk(),
        sa.Column("delivery_uuid", UUID_COL, nullable=False),
        sa.Column("notification_uuid", UUID_COL, nullable=False),
        sa.Column("channel", sa.String(32), nullable=False),
        sa.Column("status", sa.String(16), server_default="pending", nullable=False),
        sa.Column("reason", sa.String(32), nullable=True),
        sa.Column("problem", sa.Text(), nullable=True),
        _count("attempts"),
        sa.Column("next_at", TS_COL, nullable=True),
        sa.Column("lease_until", TS_COL, nullable=True),
        *_tail(),
        sa.PrimaryKeyConstraint("id", name="pk_notification_delivery"),
        sa.UniqueConstraint("delivery_uuid", name="uk_delivery_uuid"),
        sa.UniqueConstraint("notification_uuid", "channel", name="uk_delivery_channel"),
    )
    op.create_index(
        "ix_notification_delivery_tenant_uuid", "notification_delivery", ["tenant_uuid"]
    )
    op.create_index(
        "ix_delivery_next",
        "notification_delivery",
        ["next_at"],
        postgresql_where=sa.text("next_at IS NOT NULL"),
    )
    op.create_index("ix_delivery_created", "notification_delivery", ["created_at"])

    op.add_column("thread", sa.Column("scheduled_task_uuid", UUID_COL, nullable=True))
    op.add_column(
        "reminder_setting", sa.Column("default_channels", JSON_COL_NULLABLE, nullable=True)
    )
    op.add_column("reminder_setting", sa.Column("quiet_hours", JSON_COL_NULLABLE, nullable=True))


def downgrade() -> None:
    op.drop_column("reminder_setting", "quiet_hours")
    op.drop_column("reminder_setting", "default_channels")
    op.drop_column("thread", "scheduled_task_uuid")
    op.drop_table("notification_delivery")
    op.drop_table("notification")
    op.drop_table("scheduled_task_told")
    op.drop_table("scheduled_task_fire")
    op.drop_table("scheduled_task")
