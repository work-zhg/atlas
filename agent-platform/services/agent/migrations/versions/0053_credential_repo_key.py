"""凭据 · 代码仓库账号：credential_repo_key（SSH 公钥登记到 coderepo 账号上的记录）

Revision ID: 0053_credential_repo_key
Revises: 0052_ssh_key
Create Date: 2026-12-05

c4-model/agent/credentials/code-credentials-repo.html。coderepo 不记登记，实例返回的公钥 id
由 Atlas 记在这里；密钥删了、换了，按它去删实例上的旧公钥。
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from atlas_agent.db.migration_types import TS_COL, UUID_COL, now_default

revision: str = "0053_credential_repo_key"
down_revision: str | Sequence[str] | None = "0052_ssh_key"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "credential_repo_key",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("tenant_uuid", UUID_COL, nullable=False),
        sa.Column("registration_uuid", UUID_COL, nullable=False),
        sa.Column("credential_uuid", UUID_COL, nullable=False),
        sa.Column("owner_uuid", UUID_COL, nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("instance_id", sa.String(64), nullable=False),
        sa.Column("instance_name", sa.String(100), nullable=False, server_default=""),
        sa.Column("username", sa.String(128), nullable=False, server_default=""),
        sa.Column("remote_key_id", sa.String(64), nullable=True),
        sa.Column("state", sa.String(16), nullable=False),
        sa.Column("error", sa.String(256), nullable=True),
        sa.Column("actor_uuid", UUID_COL, nullable=False),
        sa.Column("created_at", TS_COL, nullable=False, server_default=now_default()),
        sa.Column("updated_at", TS_COL, nullable=False, server_default=now_default()),
        sa.PrimaryKeyConstraint("id", name="pk_credential_repo_key"),
        sa.UniqueConstraint("registration_uuid", name="uk_credential_repo_key_uuid"),
        sa.UniqueConstraint(
            "credential_uuid", "version", "instance_id", name="uk_credential_repo_key"
        ),
        sa.CheckConstraint(
            "state IN ('registered','failed','delete_pending')",
            name=op.f("ck_credential_repo_key_state_enum"),
        ),
    )
    op.create_index("ix_credential_repo_key_tenant_uuid", "credential_repo_key", ["tenant_uuid"])
    op.create_index("ix_credential_repo_key_owner", "credential_repo_key", ["owner_uuid"])
    op.create_index("ix_credential_repo_key_state", "credential_repo_key", ["state"])


def downgrade() -> None:
    op.drop_table("credential_repo_key")
