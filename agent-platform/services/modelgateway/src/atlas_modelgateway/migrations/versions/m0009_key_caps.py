"""个人 Key 加管理员定的上限

Revision ID: m0009
Revises: m0008
Create Date: 2026-12-24

原来管理员和本人改的是同一组限额（月预算、每分钟请求数、有效期），管理员设了，本人能改掉。
现在管理员定的单独存一份，本人只能在里面改。

★ 存量的分不出是谁设的：都算本人自己定的，上限为空。要管住的，管理员重新定一次。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "m0009"
down_revision = "m0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("gw_api_key", sa.Column("cap_monthly_budget", sa.Numeric(18, 4), nullable=True))
    op.add_column("gw_api_key", sa.Column("cap_rpm", sa.Integer(), nullable=True))
    op.add_column(
        "gw_api_key", sa.Column("cap_expires_at", sa.DateTime(timezone=True), nullable=True)
    )


def downgrade() -> None:
    for name in ("cap_expires_at", "cap_rpm", "cap_monthly_budget"):
        op.drop_column("gw_api_key", name)
