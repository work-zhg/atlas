"""智能体凭据 · SSH 密钥：ssh_key、ssh_key_event、ssh_key_delivery

Revision ID: 0052_ssh_key
Revises: 0051_sandbox_token_kms
Create Date: 2026-12-01

c4-model/agent/credentials/design-credentials.html。权限主体（人或数字员工）自己的 SSH 密钥：
私钥只存 KMS 密文（密钥 atlas.ssh-key）；操作记录、下发记录只追加、密钥删了还在。
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from atlas_agent.db.migration_types import TS_COL, UUID_COL, now_default

revision: str = "0052_ssh_key"
down_revision: str | Sequence[str] | None = "0051_sandbox_token_kms"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _stamps() -> list[sa.Column]:
    return [
        sa.Column("created_at", TS_COL, nullable=False, server_default=now_default()),
        sa.Column("updated_at", TS_COL, nullable=False, server_default=now_default()),
    ]


def upgrade() -> None:
    op.create_table(
        "ssh_key",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("tenant_uuid", UUID_COL, nullable=False),
        sa.Column("key_uuid", UUID_COL, nullable=False),
        sa.Column("owner_uuid", UUID_COL, nullable=False),
        sa.Column("owner_kind", sa.String(16), nullable=False),
        sa.Column("agent_uuid", UUID_COL, nullable=True),
        sa.Column("name", sa.String(64), nullable=False),
        sa.Column("host", sa.String(253), nullable=False),
        sa.Column("port", sa.Integer(), nullable=False, server_default=sa.text("22")),
        sa.Column("public_key", sa.Text(), nullable=False),
        sa.Column("fingerprint", sa.String(64), nullable=False),
        sa.Column("sealed_private", sa.Text(), nullable=False),
        sa.Column("host_keys", sa.Text(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("version", sa.Integer(), nullable=False, server_default=sa.text("1")),
        sa.Column("created_by_uuid", UUID_COL, nullable=False),
        *_stamps(),
        sa.PrimaryKeyConstraint("id", name="pk_ssh_key"),
        sa.UniqueConstraint("key_uuid", name="uk_ssh_key_uuid"),
        sa.UniqueConstraint("owner_uuid", "host", "port", name="uk_ssh_key_owner_host"),
        sa.CheckConstraint(
            "owner_kind IN ('person','digital_employee')",
            name=op.f("ck_ssh_key_owner_kind_enum"),
        ),
    )
    op.create_index("ix_ssh_key_tenant_uuid", "ssh_key", ["tenant_uuid"])

    op.create_table(
        "ssh_key_event",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("tenant_uuid", UUID_COL, nullable=False),
        sa.Column("event_uuid", UUID_COL, nullable=False),
        sa.Column("key_uuid", UUID_COL, nullable=False),
        sa.Column("owner_uuid", UUID_COL, nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("fingerprint", sa.String(64), nullable=False),
        sa.Column("key_name", sa.String(64), nullable=False),
        sa.Column("endpoint", sa.String(260), nullable=False),
        sa.Column("actor_uuid", UUID_COL, nullable=False),
        *_stamps(),
        sa.PrimaryKeyConstraint("id", name="pk_ssh_key_event"),
        sa.UniqueConstraint("event_uuid", name="uk_ssh_key_event_uuid"),
    )
    op.create_index("ix_ssh_key_event_tenant_uuid", "ssh_key_event", ["tenant_uuid"])
    op.create_index("ix_ssh_key_event_owner", "ssh_key_event", ["owner_uuid", "created_at"])

    op.create_table(
        "ssh_key_delivery",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("tenant_uuid", UUID_COL, nullable=False),
        sa.Column("delivery_uuid", UUID_COL, nullable=False),
        sa.Column("key_uuid", UUID_COL, nullable=False),
        sa.Column("key_version", sa.Integer(), nullable=False),
        sa.Column("owner_uuid", UUID_COL, nullable=False),
        sa.Column("thread_uuid", UUID_COL, nullable=False),
        sa.Column("first_at", TS_COL, nullable=False),
        sa.Column("last_at", TS_COL, nullable=False),
        *_stamps(),
        sa.PrimaryKeyConstraint("id", name="pk_ssh_key_delivery"),
        sa.UniqueConstraint("delivery_uuid", name="uk_ssh_key_delivery_uuid"),
        sa.UniqueConstraint("key_uuid", "key_version", "thread_uuid", name="uk_ssh_key_delivery"),
    )
    op.create_index("ix_ssh_key_delivery_tenant_uuid", "ssh_key_delivery", ["tenant_uuid"])
    op.create_index("ix_ssh_key_delivery_key", "ssh_key_delivery", ["key_uuid", "last_at"])


def downgrade() -> None:
    op.drop_table("ssh_key_delivery")
    op.drop_table("ssh_key_event")
    op.drop_table("ssh_key")
