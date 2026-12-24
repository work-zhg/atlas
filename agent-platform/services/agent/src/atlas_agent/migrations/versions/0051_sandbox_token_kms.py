"""沙箱令牌改交 KMS 加密：sandbox_instance 加 access_token_kms、service_token_kms，旧列 access_token 改可空

Revision ID: 0051_sandbox_token_kms
Revises: 0050_app_workspace
Create Date: 2026-12-01

c4-model/kms/design-kms.html「接入 3、4」：密钥 atlas.sandbox-token。

★ 只加列：已有沙箱的令牌由命令行 kms-migrate 逐行加密写进新列（可以重复跑）；新代码新列为空时才读
  旧列。确认都走新列以后，下个版本删旧列（access_token、service_token）。
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0051_sandbox_token_kms"
down_revision: str | Sequence[str] | None = "0050_app_workspace"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("sandbox_instance", sa.Column("access_token_kms", sa.Text(), nullable=True))
    op.add_column("sandbox_instance", sa.Column("service_token_kms", sa.Text(), nullable=True))
    op.alter_column("sandbox_instance", "access_token", existing_type=sa.Text(), nullable=True)


def downgrade() -> None:
    op.alter_column("sandbox_instance", "access_token", existing_type=sa.Text(), nullable=False)
    op.drop_column("sandbox_instance", "service_token_kms")
    op.drop_column("sandbox_instance", "access_token_kms")
