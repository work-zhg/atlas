"""账号检查没通过的原因、Key 停用的原因能按各人的语言显示

Revision ID: m0010
Revises: m0009
Create Date: 2026-12-29

只加列：check_error、block_reason 仍是当时的中文，带 _text 的列是这句话的词条和变量；
空 = 按原文显示（人自己填的停用原因也是空）。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "m0010"
down_revision = "m0009"
branch_labels = None
depends_on = None

_JSON = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")
_COLUMNS = (
    ("gw_account", "check_error_text"),
    ("gw_market_model", "check_error_text"),
    ("gw_api_key", "block_reason_text"),
)


def upgrade() -> None:
    for table, column in _COLUMNS:
        op.add_column(table, sa.Column(column, _JSON, nullable=True))


def downgrade() -> None:
    for table, column in reversed(_COLUMNS):
        op.drop_column(table, column)
