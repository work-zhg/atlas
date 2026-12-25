"""「通知过谁」记上是哪一条消息：页面要显示发没发出去，不能存下就算通知过。

Revision ID: a0002
Revises: a0001
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a0002"
down_revision: str | Sequence[str] | None = "a0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("mon_delivery", sa.Column("message_uuid", sa.Uuid(), nullable=True))


def downgrade() -> None:
    op.drop_column("mon_delivery", "message_uuid")
