"""向量放进共用表：kb_index_version 加 shared_collection

Revision ID: k0015_shared_collection
Revises: k0014_drop_review
Create Date: 2026-12-24

只加一列，已有的版本为空（继续用自己的表）。新建的库、新建的版本直接进共用表；已有的库部署后跑
python -m atlas_knowledge share-collections 搬过去（doc/design/knowledge-shared-collection-design.html §10）。
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "k0015_shared_collection"
down_revision: str | Sequence[str] | None = "k0014_drop_review"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "kb_index_version", sa.Column("shared_collection", sa.String(128), nullable=True)
    )


def downgrade() -> None:
    # 在共用表里的版本降级后找不到自己的向量：先把这些库的向量重建到自己的表里再降级
    op.drop_column("kb_index_version", "shared_collection")
