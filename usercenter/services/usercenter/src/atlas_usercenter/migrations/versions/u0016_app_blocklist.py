"""应用默认都能用（uc_tenant_app 改成黑名单）

Revision ID: u0016_app_blocklist
Revises: u0015_git_account
Create Date: 2026-12-29

· 表结构不变：status = disabled 的行表示这家企业不能用这个应用；没有行就是能用。以前 active 的行
  留着，和没有行一样。
· 以前没开通过的应用，升级以后就能用了。给这些企业的首个管理员补上应用的「企业管理员角色」，和以前
  开通时授的一样；开通过的不补，管理员自己撤掉的角色不会回来。
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "u0016_app_blocklist"
down_revision: str | Sequence[str] | None = "u0015_git_account"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        INSERT INTO uc_grant (
            uuid, tenant_uuid, kind, role_uuid, subject_type, user_uuid, include_sub, granted_at
        )
        SELECT gen_random_uuid(), u.tenant_uuid, 'role', a.tenant_admin_role_uuid, 'user',
               u.uuid, false, now()
        FROM uc_tenant t
        JOIN uc_user u ON u.uuid = t.admin_uuid AND u.status = 'active'
        CROSS JOIN uc_app a
        WHERE t.status <> 'closed'
          AND a.tenant_admin_role_uuid IS NOT NULL
          AND NOT a.is_builtin
          AND (t.is_system OR NOT a.system_only)
          AND NOT EXISTS (
              SELECT 1 FROM uc_tenant_app ta
              WHERE ta.tenant_uuid = t.uuid AND ta.app_uuid = a.uuid
          )
        ON CONFLICT DO NOTHING
        """
    )


def downgrade() -> None:
    pass
