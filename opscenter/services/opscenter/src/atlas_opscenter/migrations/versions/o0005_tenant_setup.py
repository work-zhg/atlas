"""租户操作加一种：SETUP（对已有企业补做初始化，c4-model/opscenter/code-setup.html）

Revision ID: o0005_tenant_setup
Revises: o0004_tenant_signup
Create Date: 2026-12-08

★ check 约束只写短名（kind_enum）：命名约定会补成 ck_ops_tenant_operation_kind_enum。
  o0001 建的被套了两层（见 o0002），删的时候两种名字都试。
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "o0005_tenant_setup"
down_revision: str | Sequence[str] | None = "o0004_tenant_signup"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE = "ops_tenant_operation"
_DOUBLED = "ck_ops_tenant_operation_ck_ops_tenant_operation_kind_enum"
_SINGLE = "ck_ops_tenant_operation_kind_enum"


def _drop_kind_check() -> None:
    for name in (_DOUBLED, _SINGLE):
        op.execute(f'ALTER TABLE {_TABLE} DROP CONSTRAINT IF EXISTS "{name}"')


def upgrade() -> None:
    _drop_kind_check()
    op.create_check_constraint(
        "kind_enum", _TABLE, "kind IN ('OPEN','SUSPEND','RESUME','CLOSE','BACKFILL','SETUP')"
    )


def downgrade() -> None:
    op.execute(
        "DELETE FROM ops_operation_step WHERE operation_uuid IN "
        f"(SELECT operation_uuid FROM {_TABLE} WHERE kind = 'SETUP')"
    )
    op.execute(f"DELETE FROM {_TABLE} WHERE kind = 'SETUP'")
    _drop_kind_check()
    op.create_check_constraint(
        "kind_enum", _TABLE, "kind IN ('OPEN','SUSPEND','RESUME','CLOSE','BACKFILL')"
    )
