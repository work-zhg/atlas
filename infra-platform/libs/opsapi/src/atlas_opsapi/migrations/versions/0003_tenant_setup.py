"""app_tenant_setup：初始化记录（c4-model/opscenter/design-tenant-setup.html）

Revision ID: 0003_tenant_setup
Revises: 0002_drop_tenant_state
Create Date: 2026-12-08
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from atlas_appconfig.db import UTCDateTime, UUIDType

revision: str = "0003_tenant_setup"
down_revision: str | Sequence[str] | None = "0002_drop_tenant_state"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_ID = sa.BigInteger().with_variant(sa.Integer(), "sqlite")


def upgrade() -> None:
    op.create_table(
        "app_tenant_setup",
        sa.Column("id", _ID, primary_key=True, autoincrement=True),
        sa.Column("record_uuid", UUIDType, nullable=False),
        sa.Column("tenant_uuid", UUIDType, nullable=False),
        sa.Column("item", sa.String(64), nullable=False),
        sa.Column("ref", sa.String(200), nullable=True),
        sa.Column("note", sa.String(500), nullable=False, server_default=""),
        sa.Column("operation_uuid", UUIDType, nullable=True),
        sa.Column("done_at", UTCDateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_app_tenant_setup"),
        sa.UniqueConstraint("record_uuid", name="uk_app_tenant_setup_record"),
        sa.UniqueConstraint("tenant_uuid", "item", name="uk_app_tenant_setup_item"),
    )


def downgrade() -> None:
    op.drop_table("app_tenant_setup")
