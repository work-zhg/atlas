"""日志查询库的初始表

Revision ID: b0001
Revises:
Create Date: 2026-12-24

    查询记录  lq_query_record

日志本身在日志库 VictoriaLogs 里，这里只记谁、什么时候、查了什么。
设计见 c4-model/logquery/container.html。
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b0001"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TS = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "lq_query_record",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("record_uuid", sa.Uuid(), nullable=False),
        sa.Column("operator_uuid", sa.Uuid(), nullable=True),
        sa.Column("operator_name", sa.Text(), nullable=False),
        sa.Column("request_id", sa.Text(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("service", sa.Text(), nullable=False),
        sa.Column("level", sa.Text(), nullable=False),
        sa.Column("range_start", _TS, nullable=False),
        sa.Column("range_end", _TS, nullable=False),
        sa.Column("rows", sa.Integer(), nullable=True),
        sa.Column("created_at", _TS, nullable=False),
        sa.Column("updated_at", _TS, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_lq_query_record"),
        sa.UniqueConstraint("record_uuid", name="uq_lq_query_record_record_uuid"),
    )
    op.create_index("ix_lq_query_record_created_at", "lq_query_record", ["created_at"])


def downgrade() -> None:
    op.drop_table("lq_query_record")
