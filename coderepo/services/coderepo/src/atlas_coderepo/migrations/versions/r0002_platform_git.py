"""平台 Git 服务：每家企业一条平台提供的实例，每个用户一个账号和一份令牌

Revision ID: r0002
Revises: r0001
Create Date: 2026-12-28

· cr_instance：provided（平台提供的，不在管理页面出现）、org（本企业在那台 Gitea 上的组织）、
  everyone_team（「全体成员」团队的 id）。地址不重复只管企业自己接入的；平台提供的一家最多一条。
· cr_account：token_kms（平台给这个账号分配的访问令牌，KMS 密文）、token_at、suspended（已停用）。
· 回退：平台提供的实例和它的账号对应一起删掉，Gitea 上的组织和账号不动。
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "r0002"
down_revision: str | Sequence[str] | None = "r0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "cr_instance",
        sa.Column("provided", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column("cr_instance", sa.Column("org", sa.Text(), nullable=True))
    op.add_column("cr_instance", sa.Column("everyone_team", sa.Text(), nullable=True))
    op.drop_constraint("uk_cr_instance_url", "cr_instance", type_="unique")
    op.create_index(
        "uk_cr_instance_url",
        "cr_instance",
        ["tenant_uuid", "base_url"],
        unique=True,
        postgresql_where=sa.text("NOT provided"),
    )
    op.create_index(
        "uk_cr_instance_provided",
        "cr_instance",
        ["tenant_uuid"],
        unique=True,
        postgresql_where=sa.text("provided"),
    )
    op.add_column("cr_account", sa.Column("token_kms", sa.Text(), nullable=True))
    op.add_column("cr_account", sa.Column("token_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column(
        "cr_account",
        sa.Column("suspended", sa.Boolean(), nullable=False, server_default=sa.false()),
    )


def downgrade() -> None:
    op.execute(
        "DELETE FROM cr_account WHERE instance_uuid IN"
        " (SELECT instance_uuid FROM cr_instance WHERE provided)"
    )
    op.execute("DELETE FROM cr_instance WHERE provided")
    op.drop_column("cr_account", "suspended")
    op.drop_column("cr_account", "token_at")
    op.drop_column("cr_account", "token_kms")
    op.drop_index("uk_cr_instance_provided", table_name="cr_instance")
    op.drop_index("uk_cr_instance_url", table_name="cr_instance")
    op.create_unique_constraint("uk_cr_instance_url", "cr_instance", ["tenant_uuid", "base_url"])
    op.drop_column("cr_instance", "everyone_team")
    op.drop_column("cr_instance", "org")
    op.drop_column("cr_instance", "provided")
