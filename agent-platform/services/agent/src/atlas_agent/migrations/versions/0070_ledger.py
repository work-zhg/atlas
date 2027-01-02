"""对话改成账本：五种记录、单子登记、中途插话

Revision ID: 0070_ledger
Revises: 0069_descriptions
Create Date: 2027-01-02

    message         重建：用户说的、模型的回答、工具结果、平台说明、改写，按 seq 排，只往后加
    tool_call       模型开的每一张单子：开了、动手了、有结果了；登记收进账本以后删掉
    pending_input   运行中途用户插的话，模型下一步之前收进账本
    thread_context  重建：开头（系统提示词和工具清单）、压到账本的哪一条
    run.stalled_takeovers   连着几次被接手都没有新进展
    run.model               对话里换过的模型，开跑时定下；中途再换，下一次运行才用
    sandbox_execution       删掉：命令做到哪由 tool_call 记

没有上线，旧数据不转：对话、运行和挂在它们下面的数据（事件、审批、评价、提醒、定时任务的执行记录）都清掉，
机器人的聊天从新对话开始；智能体、技能、知识库、记忆、凭据、定时任务本身不动。
回退：换回原来的表，同样清掉。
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

revision: str = "0070_ledger"
down_revision: str | Sequence[str] | None = "0069_descriptions"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _pk() -> sa.Column:
    return sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True)


def _tenant() -> sa.Column:
    return sa.Column("tenant_uuid", UUID_COL, nullable=False)


def _times() -> list[sa.Column]:
    return [
        sa.Column("created_at", TS_COL, server_default=now_default(), nullable=False),
        sa.Column("updated_at", TS_COL, server_default=now_default(), nullable=False),
    ]


_GONE = (
    "message_feedback",
    "run_event",
    "run_state",
    "approval",
    "cli_session",
    "thread_memory",
    "memory_backfill",
    "reminder",
    "scheduled_task_fire",
    "run",
    "thread",
)


def _forget_conversations() -> None:
    for table in _GONE:
        op.execute(f"DELETE FROM {table}")
    op.execute("UPDATE notification SET thread_uuid = NULL")
    op.execute(
        "UPDATE bot_conversation SET thread_uuid = NULL, run_uuid = NULL, batch_uuid = NULL, "
        "asking = NULL, live = NULL, told = '[]', next_at = NULL, "
        "lease_until = NULL"
    )
    op.drop_table("message")
    op.drop_table("thread_context")


def upgrade() -> None:
    _forget_conversations()
    op.drop_table("sandbox_execution")
    op.drop_column("bot_conversation", "last_run_uuid")

    op.create_table(
        "message",
        _pk(),
        sa.Column("message_uuid", UUID_COL, nullable=False),
        sa.Column("thread_uuid", UUID_COL, nullable=False),
        sa.Column("run_uuid", UUID_COL, nullable=True),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("content", JSON_COL, nullable=False),
        sa.Column("protocol", sa.String(32), nullable=True),
        sa.Column("model", sa.String(128), nullable=True),
        sa.Column("created_at", TS_COL, nullable=False),
        _tenant(),
        sa.PrimaryKeyConstraint("id", name="pk_message"),
        sa.UniqueConstraint("message_uuid", name="uk_message_uuid"),
        sa.UniqueConstraint("thread_uuid", "seq", name="uk_message_seq"),
        sa.CheckConstraint(
            "kind IN ('user','reply','results','notice','rewrite')",
            name=op.f("ck_message_kind_enum"),
        ),
    )
    op.create_index("ix_message_run", "message", ["run_uuid"])

    op.create_table(
        "tool_call",
        _pk(),
        sa.Column("run_uuid", UUID_COL, nullable=False),
        sa.Column("thread_uuid", UUID_COL, nullable=False),
        sa.Column("call_id", sa.String(128), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("tool", sa.String(128), nullable=False),
        sa.Column("args", JSON_COL, nullable=False),
        sa.Column("broken", sa.Text(), nullable=True),
        sa.Column("changes", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("status", sa.String(16), server_default="open", nullable=False),
        sa.Column("mark", JSON_COL_NULLABLE, nullable=True),
        sa.Column("result", JSON_COL_NULLABLE, nullable=True),
        *_times(),
        _tenant(),
        sa.PrimaryKeyConstraint("id", name="pk_tool_call"),
        sa.UniqueConstraint("run_uuid", "call_id", name="uk_tool_call"),
        sa.CheckConstraint(
            "status IN ('open','started','done')", name=op.f("ck_tool_call_status_enum")
        ),
    )
    op.create_index("ix_tool_call_thread", "tool_call", ["thread_uuid"])

    op.create_table(
        "pending_input",
        _pk(),
        sa.Column("input_uuid", UUID_COL, nullable=False),
        sa.Column("thread_uuid", UUID_COL, nullable=False),
        sa.Column("run_uuid", UUID_COL, nullable=False),
        sa.Column("created_by_uuid", UUID_COL, nullable=False),
        sa.Column("content", JSON_COL, nullable=False),
        sa.Column("status", sa.String(16), server_default="waiting", nullable=False),
        *_times(),
        _tenant(),
        sa.PrimaryKeyConstraint("id", name="pk_pending_input"),
        sa.UniqueConstraint("input_uuid", name="uk_pending_input_uuid"),
        sa.CheckConstraint(
            "status IN ('waiting','returned')", name=op.f("ck_pending_input_status_enum")
        ),
    )
    op.create_index("ix_pending_input_thread", "pending_input", ["thread_uuid", "id"])
    op.create_index("ix_pending_input_run", "pending_input", ["run_uuid"])

    op.create_table(
        "thread_context",
        _pk(),
        sa.Column("thread_uuid", UUID_COL, nullable=False),
        sa.Column("opening", JSON_COL_NULLABLE, nullable=True),
        sa.Column("compact_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("compacted_to", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("loaded", JSON_COL_NULLABLE, nullable=True),
        *_times(),
        _tenant(),
        sa.PrimaryKeyConstraint("id", name="pk_thread_context"),
        sa.UniqueConstraint("thread_uuid", name="uk_thread_context_thread"),
    )
    for table in ("message", "tool_call", "pending_input", "thread_context"):
        op.create_index(f"ix_{table}_tenant_uuid", table, ["tenant_uuid"])

    op.add_column(
        "run",
        sa.Column("stalled_takeovers", sa.Integer(), server_default=sa.text("0"), nullable=False),
    )
    op.add_column("run", sa.Column("model", sa.String(128), nullable=True))


def downgrade() -> None:
    op.drop_column("run", "model")
    op.drop_column("run", "stalled_takeovers")
    op.add_column("bot_conversation", sa.Column("last_run_uuid", UUID_COL, nullable=True))
    _forget_conversations()
    op.drop_table("pending_input")
    op.drop_table("tool_call")

    op.create_table(
        "message",
        _pk(),
        sa.Column("message_uuid", UUID_COL, nullable=False),
        sa.Column("thread_uuid", UUID_COL, nullable=False),
        sa.Column("run_uuid", UUID_COL, nullable=True),
        sa.Column("role", sa.String(16), nullable=False),
        sa.Column("kind", sa.String(16), server_default="chat", nullable=False),
        sa.Column("content", JSON_COL, nullable=False),
        sa.Column("created_at", TS_COL, nullable=False),
        _tenant(),
        sa.PrimaryKeyConstraint("id", name="pk_message"),
        sa.UniqueConstraint("message_uuid", name="uk_message_uuid"),
        sa.CheckConstraint("role IN ('user','assistant')", name=op.f("ck_message_role_enum")),
        sa.CheckConstraint("kind IN ('chat','tool_result')", name=op.f("ck_message_kind_enum")),
    )
    op.create_index("ix_message_thread", "message", ["thread_uuid", "created_at"])
    op.create_table(
        "thread_context",
        _pk(),
        sa.Column("thread_uuid", UUID_COL, nullable=False),
        sa.Column("summary", sa.Text(), nullable=True),
        sa.Column("summary_upto", TS_COL, nullable=True),
        sa.Column("compact_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("failure_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("loaded", JSON_COL_NULLABLE, nullable=True),
        *_times(),
        _tenant(),
        sa.PrimaryKeyConstraint("id", name="pk_thread_context"),
        sa.UniqueConstraint("thread_uuid", name="uk_thread_context_thread"),
        sa.CheckConstraint(
            "(summary IS NULL) = (summary_upto IS NULL)",
            name=op.f("ck_thread_context_summary_pair"),
        ),
    )
    op.create_table(
        "sandbox_execution",
        _pk(),
        sa.Column("execution_uuid", UUID_COL, nullable=False),
        sa.Column("run_uuid", UUID_COL, nullable=False),
        sa.Column("tool_call_id", sa.String(128), nullable=False),
        sa.Column("sandbox_uuid", UUID_COL, nullable=False),
        sa.Column("cmd_id", sa.String(128), nullable=True),
        *_times(),
        _tenant(),
        sa.PrimaryKeyConstraint("id", name="pk_sandbox_execution"),
        sa.UniqueConstraint("execution_uuid", name="uk_sandbox_execution_uuid"),
        sa.UniqueConstraint("run_uuid", "tool_call_id", name="uk_sandbox_execution_call"),
    )
    for table in ("message", "thread_context", "sandbox_execution"):
        op.create_index(f"ix_{table}_tenant_uuid", table, ["tenant_uuid"])
