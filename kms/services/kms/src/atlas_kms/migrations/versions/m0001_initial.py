"""KMS 库：密钥、版本、包过的材料、密钥上的调用方、审计

Revision ID: m0001_initial
Revises:
Create Date: 2026-11-30
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "m0001_initial"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_JSON = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")
_TS = sa.DateTime(timezone=True)


def _id(table: str) -> list[sa.SchemaItem]:
    return [
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.PrimaryKeyConstraint("id", name=f"pk_{table}"),
    ]


def upgrade() -> None:
    op.create_table(
        "kms_key",
        *_id("kms_key"),
        sa.Column("key_uuid", sa.Uuid, nullable=False),
        sa.Column("code", sa.String(64), nullable=False),
        sa.Column("purpose", sa.String(200), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("primary_version", sa.Integer, nullable=False),
        sa.Column("row_version", sa.Integer, nullable=False),
        sa.Column("created_by_uuid", sa.Uuid, nullable=True),
        sa.Column("created_at", _TS, nullable=False),
        sa.Column("updated_at", _TS, nullable=False),
        sa.UniqueConstraint("key_uuid", name="uq_kms_key_key_uuid"),
        sa.UniqueConstraint("code", name="uq_kms_key_code"),
    )
    op.create_table(
        "kms_key_version",
        *_id("kms_key_version"),
        sa.Column("version_uuid", sa.Uuid, nullable=False),
        sa.Column("key_uuid", sa.Uuid, nullable=False),
        sa.Column("version", sa.Integer, nullable=False),
        sa.Column("state", sa.String(16), nullable=False),
        sa.Column("destroy_after", _TS, nullable=True),
        sa.Column("state_changed_by_uuid", sa.Uuid, nullable=True),
        sa.Column("state_changed_at", _TS, nullable=True),
        sa.Column("created_at", _TS, nullable=False),
        sa.Column("destroyed_at", _TS, nullable=True),
        sa.UniqueConstraint("version_uuid", name="uq_kms_key_version_version_uuid"),
        sa.UniqueConstraint("key_uuid", "version", name="uk_key_version"),
    )
    op.create_index("ix_key_version_destroy", "kms_key_version", ["state", "destroy_after"])

    op.create_table(
        "kms_key_material",
        *_id("kms_key_material"),
        sa.Column("material_uuid", sa.Uuid, nullable=False),
        sa.Column("key_uuid", sa.Uuid, nullable=False),
        sa.Column("version", sa.Integer, nullable=False),
        sa.Column("root_id", sa.String(16), nullable=False),
        sa.Column("wrapped", sa.LargeBinary, nullable=False),
        sa.Column("created_at", _TS, nullable=False),
        sa.Column("rewrapped_at", _TS, nullable=True),
        sa.UniqueConstraint("material_uuid", name="uq_kms_key_material_material_uuid"),
        sa.UniqueConstraint("key_uuid", "version", name="uk_material_version"),
    )
    op.create_index("ix_material_root", "kms_key_material", ["root_id"])

    op.create_table(
        "kms_grant",
        *_id("kms_grant"),
        sa.Column("grant_uuid", sa.Uuid, nullable=False),
        sa.Column("key_uuid", sa.Uuid, nullable=False),
        sa.Column("caller_code", sa.String(64), nullable=False),
        sa.Column("operation", sa.String(16), nullable=False),
        sa.Column("created_by_uuid", sa.Uuid, nullable=True),
        sa.Column("created_at", _TS, nullable=False),
        sa.UniqueConstraint("grant_uuid", name="uq_kms_grant_grant_uuid"),
        sa.UniqueConstraint("key_uuid", "caller_code", "operation", name="uk_grant"),
    )
    op.create_index("ix_grant_caller", "kms_grant", ["caller_code"])

    op.create_table(
        "kms_audit_event",
        *_id("kms_audit_event"),
        sa.Column("event_uuid", sa.Uuid, nullable=False),
        sa.Column("created_at", _TS, nullable=False),
        sa.Column("category", sa.String(8), nullable=False),
        sa.Column("action", sa.String(24), nullable=False),
        sa.Column("key_uuid", sa.Uuid, nullable=True),
        sa.Column("key_code", sa.String(64), nullable=True),
        sa.Column("version", sa.Integer, nullable=True),
        sa.Column("caller_code", sa.String(64), nullable=True),
        sa.Column("actor_uid", sa.Uuid, nullable=True),
        sa.Column("actor_name", sa.String(64), nullable=True),
        sa.Column("tenant_uuid", sa.Uuid, nullable=True),
        sa.Column("params", _JSON, nullable=True),
        sa.Column("outcome", sa.String(8), nullable=False),
        sa.Column("reason", sa.String(64), nullable=True),
        sa.Column("request_id", sa.String(64), nullable=True),
        sa.Column("instance", sa.String(64), nullable=True),
        sa.UniqueConstraint("event_uuid", name="uq_kms_audit_event_event_uuid"),
    )
    op.create_index("ix_audit_key_time", "kms_audit_event", ["key_uuid", "created_at"])
    op.create_index("ix_audit_caller_time", "kms_audit_event", ["caller_code", "created_at"])
    op.create_index("ix_audit_tenant_time", "kms_audit_event", ["tenant_uuid", "created_at"])
    op.create_index("ix_audit_time", "kms_audit_event", ["created_at"])


def downgrade() -> None:
    for t in ("kms_audit_event", "kms_grant", "kms_key_material", "kms_key_version", "kms_key"):
        op.drop_table(t)
