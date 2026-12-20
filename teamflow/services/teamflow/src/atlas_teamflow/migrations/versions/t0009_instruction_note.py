"""instruction_note：指令里人写的那句话

    tf_node_instruction.note   退回后重做（revise）时的退回意见。步骤页只给人看这一句，
                               不把拼好的整段系统指令摊在对话里（TeamFlow 走查 2026-12-16 #4）

存量的为空：页面上只显示「第 N 轮」。

Revision ID: t0009
Revises: t0008
Create Date: 2026-12-19
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "t0009"
down_revision: str | Sequence[str] | None = "t0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("tf_node_instruction", sa.Column("note", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("tf_node_instruction", "note")
