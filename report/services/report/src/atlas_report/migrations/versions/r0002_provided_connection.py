"""分析库多一种来历：平台提供的连接；多一种库：StarRocks

Revision ID: r0002
Revises: r0001
Create Date: 2026-12-22

    source / provider   own 企业自己添加的 / provided 平台提供的，provider 是谁登记的
    password_kms        可以为空：平台撤销一个连接时清掉密码，行留着（上面可能还建着数据集）
    status              多一个 revoked
    唯一索引             名字在同一种来历里不重复；一个企业、一个提供方只有一条

存量的连接都是企业自己添加的，行为不变。
★ 回退：平台提供的连接先删掉（老代码不认识 StarRocks，也不许密码为空）。
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "r0002"
down_revision: str | Sequence[str] | None = "r0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE = "rp_connection"


def _checks(kinds: str, statuses: str) -> None:
    op.drop_constraint("ck_rp_connection_kind_enum", TABLE, type_="check")
    op.drop_constraint("ck_rp_connection_status_enum", TABLE, type_="check")
    op.create_check_constraint("ck_rp_connection_kind_enum", TABLE, f"kind IN ({kinds})")
    op.create_check_constraint("ck_rp_connection_status_enum", TABLE, f"status IN ({statuses})")


def upgrade() -> None:
    op.add_column(TABLE, sa.Column("source", sa.String(16), nullable=False, server_default="own"))
    op.add_column(TABLE, sa.Column("provider", sa.String(64), nullable=True))
    op.alter_column(TABLE, "password_kms", existing_type=sa.Text(), nullable=True)
    _checks("'postgresql','doris','starrocks'", "'ok','unreachable','auth_failed','revoked'")
    op.create_check_constraint(
        "ck_rp_connection_source_enum",
        TABLE,
        "(source = 'own' AND provider IS NULL) OR (source = 'provided' AND provider IS NOT NULL)",
    )
    op.create_check_constraint(
        "ck_rp_connection_password", TABLE, "password_kms IS NOT NULL OR status = 'revoked'"
    )
    op.drop_index("uk_rp_connection_name", table_name=TABLE)
    op.create_index("uk_rp_connection_name", TABLE, ["tenant_uuid", "source", "name"], unique=True)
    op.create_index("uk_rp_connection_provider", TABLE, ["tenant_uuid", "provider"], unique=True)


def downgrade() -> None:
    op.execute(f"DELETE FROM {TABLE} WHERE source = 'provided' OR kind = 'starrocks'")
    op.drop_index("uk_rp_connection_provider", table_name=TABLE)
    op.drop_index("uk_rp_connection_name", table_name=TABLE)
    op.create_index("uk_rp_connection_name", TABLE, ["tenant_uuid", "name"], unique=True)
    op.drop_constraint("ck_rp_connection_password", TABLE, type_="check")
    op.drop_constraint("ck_rp_connection_source_enum", TABLE, type_="check")
    _checks("'postgresql','doris'", "'ok','unreachable','auth_failed'")
    op.alter_column(TABLE, "password_kms", existing_type=sa.Text(), nullable=False)
    op.drop_column(TABLE, "provider")
    op.drop_column(TABLE, "source")
