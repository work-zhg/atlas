"""智能体草稿的编辑版本：多人同时编辑不再互相覆盖（多人验证 2026-12-14 #8）

Revision ID: 0055_agent_draft_rev
Revises: 0054_credential
Create Date: 2026-12-14

agent.draft_rev              编辑版本：草稿或当前版本每变一次加一。编辑器保存草稿、发布、放弃修改时
                             带上自己载入时看到的，对不上回 409，提示谁刚改过
agent.draft_updated_by_uuid  最后一次改编辑状态（存草稿、放弃修改、发布）的人
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from atlas_agent.db.migration_types import UUID_COL

revision: str = "0055_agent_draft_rev"
down_revision: str | Sequence[str] | None = "0054_credential"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("agent", sa.Column("draft_rev", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("agent", sa.Column("draft_updated_by_uuid", UUID_COL, nullable=True))


def downgrade() -> None:
    op.drop_column("agent", "draft_updated_by_uuid")
    op.drop_column("agent", "draft_rev")
