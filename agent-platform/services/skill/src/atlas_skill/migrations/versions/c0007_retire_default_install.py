"""技能市场去掉「开通时默认安装」：新租户装哪些改由 Atlas 的配置定（setup.skills）

Revision ID: c0007_retire_default_install
Revises: c0006_row_keys
Create Date: 2026-12-09

用户 12-09 定：新租户的技能只在一处配置（Atlas 的应用配置），Atlas 开通时经技能应用的内部接口按清单
从市场装；市场上的开关和技能应用自己的初始化项「默认技能」一起退役。
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c0007_retire_default_install"
down_revision: str | Sequence[str] | None = "c0006_row_keys"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_column("market_skill", "install_by_default")


def downgrade() -> None:
    op.add_column(
        "market_skill",
        sa.Column("install_by_default", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
