"""应用不再有可访问范围：租户开通了就全员可用

Revision ID: u0013_app_no_scope
Revises: u0012_tenant_signup
Create Date: 2026-12-21

· 删 uc_app_scope_dept（按部门的可访问范围）和 uc_tenant_app.scope_all。
· 回退：表重建为空、scope_all 全部置 true —— 回退后行为与现在一致（全员可用），原来的部门范围不恢复。
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "u0013_app_no_scope"
down_revision: str | Sequence[str] | None = "u0012_tenant_signup"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_table("uc_app_scope_dept")
    op.drop_column("uc_tenant_app", "scope_all")


def downgrade() -> None:
    op.add_column(
        "uc_tenant_app",
        sa.Column("scope_all", sa.Boolean(), nullable=False, server_default=sa.true()),
    )
    op.alter_column("uc_tenant_app", "scope_all", server_default=None)
    op.create_table(
        "uc_app_scope_dept",
        sa.Column("app_uuid", sa.Uuid(), nullable=False),
        sa.Column("dept_uuid", sa.Uuid(), nullable=False),
        sa.Column("tenant_uuid", sa.Uuid(), nullable=False),
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("uuid", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["app_uuid"], ["uc_app.uuid"], name="fk_uc_app_scope_dept_app_uuid", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["tenant_uuid"], ["uc_tenant.uuid"], name="fk_uc_app_scope_dept_tenant_uuid"
        ),
        sa.ForeignKeyConstraint(
            ["tenant_uuid", "dept_uuid"],
            ["uc_dept.tenant_uuid", "uc_dept.uuid"],
            name="fk_uc_app_scope_dept_dept",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_uc_app_scope_dept"),
        sa.UniqueConstraint("app_uuid", "dept_uuid", name="uq_uc_app_scope"),
        sa.UniqueConstraint("uuid", name="uq_uc_app_scope_dept_uuid"),
    )
