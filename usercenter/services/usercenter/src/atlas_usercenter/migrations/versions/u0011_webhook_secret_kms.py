"""应用的 Webhook 签名密钥改存 KMS 密文：uc_app.webhook_secret_enc（LargeBinary）→ webhook_secret_kms（Text）

Revision ID: u0011_webhook_secret_kms
Revises: u0010_system_tenant
Create Date: 2026-12-01

c4-model/kms/design-kms.html「接入 4」：密钥 uc.webhook，调用方 usercenter（加密、解密）。

★ Webhook 还没做，旧列一直是空的：直接换列，不用迁数据。做 Webhook 时，保存签名密钥前请 KMS 加密、
  发请求签名前解密（atlas_kmsclient），这一列只放 KMS 的一行密文。
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "u0011_webhook_secret_kms"
down_revision: str | Sequence[str] | None = "u0010_system_tenant"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_column("uc_app", "webhook_secret_enc")
    op.add_column("uc_app", sa.Column("webhook_secret_kms", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("uc_app", "webhook_secret_kms")
    op.add_column("uc_app", sa.Column("webhook_secret_enc", sa.LargeBinary(), nullable=True))
