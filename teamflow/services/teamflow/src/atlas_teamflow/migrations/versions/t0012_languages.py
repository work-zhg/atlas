"""流程记下发起人的语言；通知和没送出去的原因另存一份能换语言的

方案见 agent-platform/doc/design/i18n-design.html。

Revision ID: t0012
Revises: t0011
Create Date: 2026-12-29
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "t0012"
down_revision: str | Sequence[str] | None = "t0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "tf_process",
        sa.Column("locale", sa.String(16), nullable=False, server_default="zh-CN"),
    )
    op.add_column("tf_notification", sa.Column("text_text", JSONB(), nullable=True))
    op.add_column("tf_node_instruction", sa.Column("last_error_text", JSONB(), nullable=True))


def downgrade() -> None:
    op.drop_column("tf_node_instruction", "last_error_text")
    op.drop_column("tf_notification", "text_text")
    op.drop_column("tf_process", "locale")
