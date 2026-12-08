"""自助注册企业（c4-model/opscenter/design-tenant-signup.html）：应用的租户管理员角色；人可以没有邮箱

Revision ID: u0012_tenant_signup
Revises: u0011_webhook_secret_kms
Create Date: 2026-12-08

· uc_app 加 tenant_admin_role_uuid：这个应用的哪个内置角色给企业管理员用。给租户开通应用时授给租户的
  首个管理员（运营开通、自助注册一样）。角色删了置空。
· 去掉 ck_uc_user_human_email：自助注册的首个管理员自己设了密码，没有邮箱。别的人照旧必填，由服务层校验。
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "u0012_tenant_signup"
down_revision: str | Sequence[str] | None = "u0011_webhook_secret_kms"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("uc_app", sa.Column("tenant_admin_role_uuid", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "fk_uc_app_tenant_admin_role_uuid",
        "uc_app",
        "uc_role",
        ["tenant_admin_role_uuid"],
        ["uuid"],
        ondelete="SET NULL",
    )
    # op.f：已经是完整的名字，别再套命名约定（u0006 也是这样建的）
    op.drop_constraint(op.f("ck_uc_user_human_email"), "uc_user", type_="check")


def downgrade() -> None:
    op.create_check_constraint(
        op.f("ck_uc_user_human_email"), "uc_user", "user_type = 'digital' OR email IS NOT NULL"
    )
    op.drop_constraint("fk_uc_app_tenant_admin_role_uuid", "uc_app", type_="foreignkey")
    op.drop_column("uc_app", "tenant_admin_role_uuid")
