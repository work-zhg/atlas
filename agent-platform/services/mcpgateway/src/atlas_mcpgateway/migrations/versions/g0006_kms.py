"""上游凭据、智能体 Key 原文改交 KMS：加列放 KMS 密文；认 Key 改按摘要

Revision ID: g0006
Revises: g0005
Create Date: 2026-12-01

c4-model/kms/design-kms.html「接入 3、4」：密钥 mcp.upstream、mcp.client-key。

★ 摘要、末 4 位在这里由现有的明文算好：发版后马上按摘要认 Key，不用等 kms-migrate。
★ KMS 密文的新列先空着：已有数据由命令行 kms-migrate 逐行加密写进去（可以重复跑）；新代码新列为空时
  才读旧列。确认都走新列以后，下个版本删旧列（credential_secret、mcp_api_key.secret）。
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "g0006"
down_revision: str | Sequence[str] | None = "g0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_SERVICES = ("mcp_service", "mcp_platform_service")


def upgrade() -> None:
    for table in _SERVICES:
        op.add_column(table, sa.Column("credential_secret_kms", sa.Text(), nullable=True))
        op.add_column(
            table,
            sa.Column("credential_tail", sa.String(8), server_default="", nullable=False),
        )
        op.execute(
            f"UPDATE {table} SET credential_tail = right(credential_secret, 4)"
            " WHERE credential_secret IS NOT NULL"
        )

    op.add_column("mcp_api_key", sa.Column("secret_digest", sa.String(64), nullable=True))
    op.add_column(
        "mcp_api_key", sa.Column("secret_tail", sa.String(8), server_default="", nullable=False)
    )
    op.add_column("mcp_api_key", sa.Column("secret_kms", sa.Text(), nullable=True))
    op.execute(
        "UPDATE mcp_api_key SET"
        " secret_digest = encode(sha256(convert_to(secret, 'UTF8')), 'hex'),"
        " secret_tail = right(secret, 4)"
    )
    op.alter_column("mcp_api_key", "secret_digest", nullable=False)
    op.create_unique_constraint("uq_mcp_api_key_secret_digest", "mcp_api_key", ["secret_digest"])
    op.alter_column("mcp_api_key", "secret", existing_type=sa.String(80), nullable=True)


def downgrade() -> None:
    op.alter_column("mcp_api_key", "secret", existing_type=sa.String(80), nullable=False)
    op.drop_constraint("uq_mcp_api_key_secret_digest", "mcp_api_key", type_="unique")
    for column in ("secret_kms", "secret_tail", "secret_digest"):
        op.drop_column("mcp_api_key", column)
    for table in _SERVICES:
        op.drop_column(table, "credential_tail")
        op.drop_column(table, "credential_secret_kms")
