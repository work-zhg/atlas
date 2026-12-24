"""删掉接口令牌表：换令牌的接口（/open/v1/auth/token）没有调用方，已经删了

Revision ID: u0014_drop_app_token
Revises: u0013_app_no_scope
Create Date: 2026-12-23

· 表里只有 2 小时内有效的令牌摘要，没有接口认它们，删了不丢东西。
· 回退：表重建为空。
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "u0014_drop_app_token"
down_revision: str | Sequence[str] | None = "u0013_app_no_scope"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_table("uc_app_token")


def downgrade() -> None:
    op.create_table(
        "uc_app_token",
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("app_uuid", sa.Uuid(), nullable=False),
        sa.Column("tenant_uuid", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("uuid", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["app_uuid"], ["uc_app.uuid"], name="fk_uc_app_token_app_uuid", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["tenant_uuid"],
            ["uc_tenant.uuid"],
            name="fk_uc_app_token_tenant_uuid",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_uc_app_token"),
        sa.UniqueConstraint("token_hash", name="uq_uc_app_token_token_hash"),
        sa.UniqueConstraint("uuid", name="uq_uc_app_token_uuid"),
    )
    op.create_index("ix_uc_app_token_app_uuid", "uc_app_token", ["app_uuid"])
