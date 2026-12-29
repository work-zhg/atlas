"""数据源的名称、说明、连不上的原因能按各人的语言显示

Revision ID: r0004
Revises: r0003
Create Date: 2026-12-29

    rp_connection   name_text / description_text / status_reason_text
                    这句话的词条或各语言写法；空 = 按原文显示

只加列，老代码不认识也不受影响。
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "r0004"
down_revision: str | Sequence[str] | None = "r0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

COLUMNS = ("name_text", "description_text", "status_reason_text")


def upgrade() -> None:
    for name in COLUMNS:
        op.add_column("rp_connection", sa.Column(name, JSONB(), nullable=True))


def downgrade() -> None:
    for name in reversed(COLUMNS):
        op.drop_column("rp_connection", name)
