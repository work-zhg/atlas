"""智能体的机器人：agent_bot、bot_conversation、bot_inbox

Revision ID: 0063_bots
Revises: 0062_thread_platform_services
Create Date: 2026-12-25

    agent_bot          哪个智能体用哪个机器人（凭据和连接在消息服务）
    bot_conversation   渠道里的一个会话对应哪段对话、正在做哪一轮
    bot_inbox          消息服务送来的消息，按编号去重

回退：删掉三张表。消息服务里的机器人不受影响，要另外删。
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

revision: str = "0063_bots"
down_revision: str | Sequence[str] | None = "0062_thread_platform_services"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _pk() -> sa.Column:
    return sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True)


def _stamps() -> list[sa.Column]:
    return [
        sa.Column("created_at", TS_COL, server_default=now_default(), nullable=False),
        sa.Column("updated_at", TS_COL, server_default=now_default(), nullable=False),
    ]


def _table(name: str, *items: sa.Column | sa.UniqueConstraint) -> None:
    op.create_table(
        name,
        _pk(),
        *items,
        sa.Column("tenant_uuid", UUID_COL, nullable=False),
        sa.PrimaryKeyConstraint("id", name=f"pk_{name}"),
    )
    op.create_index(f"ix_{name}_tenant_uuid", name, ["tenant_uuid"])


def upgrade() -> None:
    _table(
        "agent_bot",
        sa.Column("bot_uuid", UUID_COL, nullable=False),
        sa.Column("agent_uuid", UUID_COL, nullable=False),
        sa.Column("channel", sa.String(32), nullable=False),
        sa.Column("created_by_uuid", UUID_COL, nullable=False),
        *_stamps(),
        sa.UniqueConstraint("bot_uuid", name="uk_agent_bot_uuid"),
        sa.UniqueConstraint("agent_uuid", "channel", name="uk_agent_bot_channel"),
    )
    _table(
        "bot_conversation",
        sa.Column("conversation_uuid", UUID_COL, nullable=False),
        sa.Column("chat_uuid", UUID_COL, nullable=False),
        sa.Column("bot_uuid", UUID_COL, nullable=False),
        sa.Column("chat_kind", sa.String(16), nullable=False),
        sa.Column("uid", UUID_COL, nullable=True),
        sa.Column("thread_uuid", UUID_COL, nullable=True),
        sa.Column("run_uuid", UUID_COL, nullable=True),
        sa.Column("last_run_uuid", UUID_COL, nullable=True),
        sa.Column("batch_uuid", UUID_COL, nullable=True),
        sa.Column("asking", JSON_COL_NULLABLE, nullable=True),
        sa.Column("told", JSON_COL, nullable=False),
        sa.Column("last_at", TS_COL, nullable=True),
        sa.Column("next_at", TS_COL, nullable=True),
        sa.Column("lease_until", TS_COL, nullable=True),
        sa.Column("attempts", sa.Integer(), server_default=sa.text("0"), nullable=False),
        *_stamps(),
        sa.UniqueConstraint("conversation_uuid", name="uk_bot_conversation_uuid"),
        sa.UniqueConstraint("chat_uuid", name="uk_bot_conversation_chat"),
    )
    op.create_index("ix_bot_conversation_next", "bot_conversation", ["next_at"])
    op.create_index("ix_bot_conversation_lease", "bot_conversation", ["lease_until"])
    _table(
        "bot_inbox",
        sa.Column("inbox_uuid", UUID_COL, nullable=False),
        sa.Column("chat_uuid", UUID_COL, nullable=False),
        sa.Column("uid", UUID_COL, nullable=False),
        sa.Column("sender_name", sa.Text(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("skipped", JSON_COL, nullable=False),
        sa.Column("batch_uuid", UUID_COL, nullable=True),
        sa.Column("received_at", TS_COL, nullable=False),
        sa.Column("handled_at", TS_COL, nullable=True),
        sa.UniqueConstraint("inbox_uuid", name="uk_bot_inbox_uuid"),
    )
    op.create_index("ix_bot_inbox_chat", "bot_inbox", ["chat_uuid", "handled_at"])
    op.create_index("ix_bot_inbox_handled", "bot_inbox", ["handled_at"])


def downgrade() -> None:
    for name in ("bot_inbox", "bot_conversation", "agent_bot"):
        op.drop_table(name)
