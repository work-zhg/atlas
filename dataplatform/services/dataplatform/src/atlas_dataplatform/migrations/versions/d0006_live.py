"""当天的数每几分钟更新一轮（c4-model/dataplatform/dynamic/dynamic-live-round.html）

Revision ID: d0006
Revises: d0005
Create Date: 2026-12-31

已经发布过的那些天都是凌晨算好的，所以 dp_release.settled 默认是真；
data_until 空着就按那一天的末尾算。
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d0006"
down_revision: str | Sequence[str] | None = "d0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("dp_table", sa.Column("every", sa.Text(), nullable=False, server_default="day"))
    op.add_column(
        "dp_run", sa.Column("live", sa.Boolean(), nullable=False, server_default=sa.false())
    )
    op.create_index(
        "uk_dp_batch_live",
        "dp_batch",
        ["biz_date"],
        unique=True,
        postgresql_where=sa.text("kind = 'live' AND status = 'running'"),
    )
    op.add_column("dp_release", sa.Column("data_until", sa.DateTime(timezone=True), nullable=True))
    op.add_column(
        "dp_release", sa.Column("settled", sa.Boolean(), nullable=False, server_default=sa.true())
    )
    op.add_column("dp_release", sa.Column("source_mark", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("dp_release", "source_mark")
    op.drop_column("dp_release", "settled")
    op.drop_column("dp_release", "data_until")
    op.drop_index("uk_dp_batch_live", table_name="dp_batch")
    op.drop_column("dp_run", "live")
    op.drop_column("dp_table", "every")
