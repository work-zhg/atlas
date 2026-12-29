"""客户端 Key 的名称能按各人的语言显示

Revision ID: m0011
Revises: m0010
Create Date: 2026-12-29

加一列 name_text，空 = 按 name 显示（人起的名字也是空）。
已有的只补一种：各企业初始化时登记的「系统功能」Key，这是平台起的名字，名字没被改过才补。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "m0011"
down_revision = "m0010"
branch_labels = None
depends_on = None

_JSON = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")
_SYSTEM = "Atlas 系统功能（会话标题、记忆补记、判断器）"
_ENGLISH = "Atlas system features (chat titles, after-chat memories, auto mode judge)"


def upgrade() -> None:
    op.add_column("gw_api_key", sa.Column("name_text", _JSON, nullable=True))
    key = sa.table(
        "gw_api_key",
        sa.column("client_type", sa.String),
        sa.column("client_code", sa.String),
        sa.column("name", sa.String),
        sa.column("name_text", _JSON),
    )
    op.execute(
        key.update()
        .where(
            key.c.client_type == "Service",
            key.c.client_code == "atlas-system",
            key.c.name == _SYSTEM,
        )
        .values(name_text={"said": _SYSTEM, "others": {"en-US": _ENGLISH}})
    )


def downgrade() -> None:
    op.drop_column("gw_api_key", "name_text")
