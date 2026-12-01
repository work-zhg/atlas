"""账号密钥、客户端 Key 原文改交 KMS 加密：加一列放 KMS 密文，旧列先留着

Revision ID: m0005
Revises: m0004
Create Date: 2026-12-01

c4-model/kms/design-kms.html「接入 3、4」：密钥 model.account、model.client-key。

★ 只加列：已有数据由命令行 kms-migrate 逐行加密写进新列（可以重复跑）；新代码新列为空时才读旧列。
  确认调用都走新列以后，下个版本删旧列（gw_account.secret_cipher、gw_api_key.secret）和主密钥。
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "m0005"
down_revision: str | Sequence[str] | None = "m0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("gw_account", sa.Column("secret_kms", sa.Text(), nullable=True))
    op.add_column("gw_api_key", sa.Column("secret_kms", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("gw_api_key", "secret_kms")
    op.drop_column("gw_account", "secret_kms")
