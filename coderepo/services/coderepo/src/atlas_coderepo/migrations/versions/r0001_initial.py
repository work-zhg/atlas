"""代码仓库库的初始表：实例（cr_instance）、账号对应（cr_account）

Revision ID: r0001
Revises:
Create Date: 2026-12-05

库里只存实例给不了的两样：接入了哪些实例、实例账号是平台上的谁
（c4-model/coderepo/design-coderepo.html 原理 2）。
项目、成员角色、公钥都不存。不建外键，引用由代码维护。
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "r0001"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TS = sa.DateTime(timezone=True)


def _common() -> list[sa.Column]:
    return [
        sa.Column("tenant_uuid", sa.Uuid(), nullable=False),
        sa.Column("created_at", _TS, nullable=False),
        sa.Column("updated_at", _TS, nullable=False),
    ]


def upgrade() -> None:
    op.create_table(
        "cr_instance",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("instance_uuid", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("base_url", sa.Text(), nullable=False),
        sa.Column("ssh_endpoint", sa.Text(), nullable=True),
        sa.Column("credential_kms", sa.Text(), nullable=False),
        sa.Column("credential_hint", sa.Text(), nullable=False),
        sa.Column("credential_expires_at", _TS, nullable=True),
        sa.Column("github_app_id", sa.BigInteger(), nullable=True),
        sa.Column("github_installation_id", sa.BigInteger(), nullable=True),
        sa.Column(
            "human_username_rule", sa.Text(), nullable=False, server_default="same_as_account"
        ),
        sa.Column("agent_prefix", sa.Text(), nullable=False, server_default="atlas-"),
        sa.Column("agent_mail_domain", sa.Text(), nullable=False, server_default=""),
        sa.Column("health", sa.Text(), nullable=False, server_default="ok"),
        sa.Column("health_reason", sa.Text(), nullable=True),
        sa.Column("health_since", _TS, nullable=True),
        sa.Column("row_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("created_by", sa.Text(), nullable=False),
        *_common(),
        sa.PrimaryKeyConstraint("id", name="pk_cr_instance"),
        sa.UniqueConstraint("instance_uuid", name="uq_cr_instance_instance_uuid"),
        sa.UniqueConstraint("tenant_uuid", "base_url", name="uk_cr_instance_url"),
        sa.CheckConstraint("kind IN ('gitlab','github','gitea')", name="ck_cr_instance_kind_enum"),
        sa.CheckConstraint(
            "health IN ('ok','unauthorized','unreachable')", name="ck_cr_instance_health_enum"
        ),
        sa.CheckConstraint(
            "human_username_rule IN ('same_as_account','email_prefix')",
            name="ck_cr_instance_rule_enum",
        ),
    )
    op.create_index("ix_cr_instance_tenant_uuid", "cr_instance", ["tenant_uuid"])

    op.create_table(
        "cr_account",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("account_uuid", sa.Uuid(), nullable=False),
        sa.Column("instance_uuid", sa.Uuid(), nullable=False),
        sa.Column("remote_user_id", sa.Text(), nullable=False),
        sa.Column("username", sa.Text(), nullable=False),
        sa.Column("subject_uid", sa.Text(), nullable=False),
        sa.Column("state", sa.Text(), nullable=False),
        sa.Column("created_by_platform", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("linked_by", sa.Text(), nullable=True),
        sa.Column("linked_at", _TS, nullable=True),
        *_common(),
        sa.PrimaryKeyConstraint("id", name="pk_cr_account"),
        sa.UniqueConstraint("account_uuid", name="uq_cr_account_account_uuid"),
        sa.CheckConstraint(
            "state IN ('linked','invited','rejected')", name="ck_cr_account_state_enum"
        ),
    )
    op.create_index("ix_cr_account_tenant_uuid", "cr_account", ["tenant_uuid"])
    op.create_index("ix_cr_account_subject_uid", "cr_account", ["subject_uid"])
    active = sa.text("state IN ('linked','invited')")
    op.create_index(
        "uk_cr_account_remote",
        "cr_account",
        ["instance_uuid", "remote_user_id"],
        unique=True,
        postgresql_where=active,
    )
    op.create_index(
        "uk_cr_account_subject",
        "cr_account",
        ["instance_uuid", "subject_uid"],
        unique=True,
        postgresql_where=active,
    )
    op.create_index(
        "uk_cr_account_rejected",
        "cr_account",
        ["instance_uuid", "remote_user_id", "subject_uid"],
        unique=True,
        postgresql_where=sa.text("state = 'rejected'"),
    )


def downgrade() -> None:
    op.drop_table("cr_account")
    op.drop_table("cr_instance")
