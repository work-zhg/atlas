"""所有企业共用一组数据视图，登记到用户中心（agent-platform/doc/design/data-views-design.html）

Revision ID: d0005
Revises: d0004
Create Date: 2026-12-31

以前给每家企业开的发布库（dp_outlet）留一天再删：报表平台、监控告警换到新的视图以前还在读它。
删是定时任务 dataplatform.sweep-closed 做的，它认 updated_at，所以这里改成现在。
表里没有行以后，下个版本删表。
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d0005"
down_revision: str | Sequence[str] | None = "d0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TIME = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "dp_view_registration",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("registration_uuid", sa.Uuid(), nullable=False),
        sa.Column("tenant_uuid", sa.Uuid(), nullable=False),
        sa.Column("view_name", sa.Text(), nullable=False),
        sa.Column("state", sa.Text(), nullable=False),
        sa.Column("failures", sa.Integer(), nullable=False),
        sa.Column("next_try_at", TIME, nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("registered_at", TIME, nullable=True),
        sa.Column("created_at", TIME, nullable=False),
        sa.Column("updated_at", TIME, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_dp_view_registration"),
        sa.UniqueConstraint("registration_uuid", name="uq_dp_view_registration_registration_uuid"),
    )
    op.create_index(
        "uk_dp_view_registration",
        "dp_view_registration",
        ["tenant_uuid", "view_name"],
        unique=True,
    )
    op.create_index(
        "ix_dp_view_registration_waiting", "dp_view_registration", ["state", "next_try_at"]
    )
    op.execute("UPDATE dp_outlet SET updated_at = now()")


def downgrade() -> None:
    op.drop_table("dp_view_registration")
