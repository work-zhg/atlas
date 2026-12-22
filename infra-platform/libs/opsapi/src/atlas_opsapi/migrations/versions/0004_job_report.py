"""app_job_report：每个实例的定时任务现在跑得怎么样（c4-model/infra-platform/code-jobs.html）

Revision ID: 0004_job_report
Revises: 0003_tenant_setup
Create Date: 2026-12-22
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from atlas_appconfig.db import JSONType, UTCDateTime

revision: str = "0004_job_report"
down_revision: str | Sequence[str] | None = "0003_tenant_setup"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_ID = sa.BigInteger().with_variant(sa.Integer(), "sqlite")


def upgrade() -> None:
    op.create_table(
        "app_job_report",
        sa.Column("id", _ID, primary_key=True, autoincrement=True),
        sa.Column("instance", sa.String(255), nullable=False),
        sa.Column("jobs", JSONType, nullable=False),
        sa.Column("reported_at", UTCDateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_app_job_report"),
        sa.UniqueConstraint("instance", name="uk_app_job_report_instance"),
    )


def downgrade() -> None:
    op.drop_table("app_job_report")
