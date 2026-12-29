"""入库、索引构建失败的原因能按各人的语言显示

Revision ID: k0016_error_text
Revises: k0015_shared_collection
Create Date: 2026-12-29

只加列：error 仍是当时的中文，error_text 是这句话的词条和变量；空 = 按原文显示。
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "k0016_error_text"
down_revision: str | Sequence[str] | None = "k0015_shared_collection"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_JSON = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")
_TABLES = ("kb_document", "kb_index_version")


def upgrade() -> None:
    for table in _TABLES:
        op.add_column(table, sa.Column("error_text", _JSON, nullable=True))


def downgrade() -> None:
    for table in reversed(_TABLES):
        op.drop_column(table, "error_text")
