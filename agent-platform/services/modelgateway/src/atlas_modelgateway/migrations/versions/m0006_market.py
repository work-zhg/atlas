"""模型市场：gw_market_model（平台级）、gw_market_adoption（企业添加的引用）

Revision ID: m0006
Revises: m0005
Create Date: 2026-12-08

c4-model/modelgateway/code-market.html。市场模型不属于任何租户（没有 tenant_uuid），上游的地址和密钥
只在这里；企业添加的只是引用。

★ 约束名写全（op.f）：不让命名约定再套一层。
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "m0006"
down_revision: str | Sequence[str] | None = "m0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TS = sa.DateTime(timezone=True)
_JSON = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def _row(table: str) -> list[sa.Column]:
    return [
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("uuid", sa.Uuid(), nullable=False),
        sa.Column("created_at", _TS, nullable=False),
        sa.Column("updated_at", _TS, nullable=False),
    ]


def upgrade() -> None:
    op.create_table(
        "gw_market_model",
        *_row("gw_market_model"),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("display_name", sa.String(100), nullable=False, server_default=""),
        sa.Column("kind", sa.String(16), nullable=False, server_default="chat"),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("caps", _JSON, nullable=False, server_default="{}"),
        sa.Column("price", _JSON, nullable=False, server_default="{}"),
        sa.Column("status", sa.String(16), nullable=False, server_default="listed"),
        sa.Column("delist_reason", sa.String(200), nullable=True),
        sa.Column("default_adopt", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("rpm", sa.Integer(), nullable=True),
        sa.Column("concurrency", sa.Integer(), nullable=True),
        sa.Column("provider", sa.String(64), nullable=False),
        sa.Column("endpoints", _JSON, nullable=False, server_default="{}"),
        sa.Column("upstream_model", sa.String(200), nullable=False),
        sa.Column("secret_kms", sa.Text(), nullable=True),
        sa.Column("secret_tail", sa.String(8), nullable=False, server_default=""),
        sa.Column("egress", sa.String(16), nullable=False, server_default="direct"),
        sa.Column("first_content_timeout_s", sa.Integer(), nullable=True),
        sa.Column("checked_at", _TS, nullable=True),
        sa.Column("check_error", sa.Text(), nullable=False, server_default=""),
        sa.Column("created_by", sa.String(64), nullable=False, server_default=""),
        sa.Column("updated_by", sa.String(64), nullable=False, server_default=""),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_gw_market_model")),
        sa.UniqueConstraint("uuid", name=op.f("uq_gw_market_model_uuid")),
        sa.UniqueConstraint("name", name=op.f("uq_gw_market_model_name")),
        sa.CheckConstraint(
            "status IN ('listed','delisted','disabled')", name=op.f("ck_gw_market_model_status")
        ),
        sa.CheckConstraint(
            "kind IN ('chat','embedding','rerank')", name=op.f("ck_gw_market_model_kind")
        ),
        sa.CheckConstraint("egress IN ('direct','proxy')", name=op.f("ck_gw_market_model_egress")),
    )
    op.create_table(
        "gw_market_adoption",
        *_row("gw_market_adoption"),
        sa.Column("tenant_uuid", sa.Uuid(), nullable=False),
        sa.Column("market_model_uuid", sa.Uuid(), nullable=False),
        sa.Column("visibility", sa.String(16), nullable=False, server_default="public"),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("source", sa.String(16), nullable=False, server_default="TENANT"),
        sa.Column("rpm_override", sa.Integer(), nullable=True),
        sa.Column("concurrency_override", sa.Integer(), nullable=True),
        sa.Column("created_by", sa.String(64), nullable=False, server_default=""),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_gw_market_adoption")),
        sa.UniqueConstraint("uuid", name=op.f("uq_gw_market_adoption_uuid")),
        sa.UniqueConstraint(
            "tenant_uuid", "market_model_uuid", name=op.f("uq_gw_market_adoption_tenant_model")
        ),
        sa.CheckConstraint(
            "visibility IN ('public','private')", name=op.f("ck_gw_market_adoption_visibility")
        ),
        sa.CheckConstraint(
            "source IN ('OPEN_DEFAULT','TENANT','OPS_OFFER','MIGRATED')",
            name=op.f("ck_gw_market_adoption_source"),
        ),
    )
    op.create_index(
        op.f("ix_gw_market_adoption_tenant_uuid"), "gw_market_adoption", ["tenant_uuid"]
    )
    op.create_index(
        op.f("ix_gw_market_adoption_market_model_uuid"), "gw_market_adoption", ["market_model_uuid"]
    )


def downgrade() -> None:
    op.drop_table("gw_market_adoption")
    op.drop_table("gw_market_model")
