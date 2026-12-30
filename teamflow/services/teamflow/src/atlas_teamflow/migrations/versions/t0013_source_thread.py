"""模板和流程记下来自哪段对话：同一段对话里重复建、重复发起时认得出来

方案见 agent-platform/doc/design/teamflow-chat-design.html。

Revision ID: t0013
Revises: t0012
Create Date: 2026-12-29
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "t0013"
down_revision: str | Sequence[str] | None = "t0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("tf_flow_template", sa.Column("source_thread", sa.String(64), nullable=True))
    op.add_column("tf_process", sa.Column("source_thread", sa.String(64), nullable=True))


def downgrade() -> None:
    op.drop_column("tf_process", "source_thread")
    op.drop_column("tf_flow_template", "source_thread")
