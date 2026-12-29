"""Git 账号开通到哪一步（uc_git_account）

Revision ID: u0015_git_account
Revises: u0014_drop_app_token
Create Date: 2026-12-28

· 每个用户一行：代码仓库确认过的状态、失败了几次、什么时候再试。后台任务拿它和 uc_user 对比，
  没有行的、状态对不上的就去调代码仓库；所以上线前就有的用户不用在这里补行。
· 账号和令牌在代码仓库，这里不存。
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "u0015_git_account"
down_revision: str | Sequence[str] | None = "u0014_drop_app_token"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "uc_git_account",
        sa.Column("user_uuid", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=True),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("retry_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("error", sa.String(length=300), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("tenant_uuid", sa.Uuid(), nullable=False),
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("uuid", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "status IN ('active', 'disabled')", name=op.f("ck_uc_git_account_status_enum")
        ),
        sa.ForeignKeyConstraint(
            ["tenant_uuid"], ["uc_tenant.uuid"], name="fk_uc_git_account_tenant_uuid"
        ),
        sa.ForeignKeyConstraint(
            ["user_uuid"],
            ["uc_user.uuid"],
            name="fk_uc_git_account_user_uuid",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_uc_git_account"),
        sa.UniqueConstraint("user_uuid", name="uq_uc_git_account_user_uuid"),
        sa.UniqueConstraint("uuid", name="uq_uc_git_account_uuid"),
    )


def downgrade() -> None:
    op.drop_table("uc_git_account")
