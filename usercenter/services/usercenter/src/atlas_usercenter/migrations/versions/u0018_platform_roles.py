"""角色能标「只给平台企业」；一类数据能写明允许哪些应用来查

Revision ID: u0018_platform_roles
Revises: u0017_user_locale
Create Date: 2026-12-31
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "u0018_platform_roles"
down_revision: str | Sequence[str] | None = "u0017_user_locale"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "uc_role",
        sa.Column("system_only", sa.Boolean(), server_default="false", nullable=False),
    )
    op.create_table(
        "uc_data_type_reader",
        sa.Column("data_type_uuid", sa.Uuid(), nullable=False),
        sa.Column("app_uuid", sa.Uuid(), nullable=False),
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("uuid", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["data_type_uuid"],
            ["uc_data_type.uuid"],
            name="fk_uc_data_type_reader_data_type_uuid",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["app_uuid"],
            ["uc_app.uuid"],
            name="fk_uc_data_type_reader_app_uuid",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_uc_data_type_reader"),
        sa.UniqueConstraint("data_type_uuid", "app_uuid", name="uq_uc_data_type_reader"),
        sa.UniqueConstraint("uuid", name="uq_uc_data_type_reader_uuid"),
    )


def downgrade() -> None:
    op.drop_table("uc_data_type_reader")
    op.drop_column("uc_role", "system_only")
