"""notification_per_process：同一条流程的通知合成一条

一个人在一条流程上只留一条通知，新事件到了改成最新的状态、重新标未读（TeamFlow 走查 2026-12-16 #6）。
加 process_uuid（按来源事件补上）、updated_at（存量取 created_at）；每人每条流程只留事件最新的那条；
唯一键从（事件，人）换成（流程，人）。

Revision ID: t0011
Revises: t0010
Create Date: 2026-12-20
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "t0011"
down_revision: str | Sequence[str] | None = "t0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("tf_notification", sa.Column("process_uuid", sa.Uuid(), nullable=True))
    op.add_column(
        "tf_notification", sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.execute(
        """
        UPDATE tf_notification n
        SET process_uuid = e.process_uuid, updated_at = n.created_at
        FROM tf_process_event e
        WHERE e.id = n.event_id
        """
    )
    # 来源事件已经不在的（不会再有）直接删；每人每条流程只留事件最新的那条
    op.execute("DELETE FROM tf_notification WHERE process_uuid IS NULL")
    op.execute(
        """
        DELETE FROM tf_notification n
        USING tf_notification m
        WHERE m.uid = n.uid AND m.process_uuid = n.process_uuid AND m.event_id > n.event_id
        """
    )
    op.alter_column("tf_notification", "process_uuid", nullable=False)
    op.alter_column("tf_notification", "updated_at", nullable=False)
    op.drop_constraint("uq_tf_notification", "tf_notification", type_="unique")
    op.create_unique_constraint(
        "uq_tf_notification_process", "tf_notification", ["process_uuid", "uid"]
    )


def downgrade() -> None:
    # 合掉的旧通知不还原
    op.drop_constraint("uq_tf_notification_process", "tf_notification", type_="unique")
    op.create_unique_constraint("uq_tf_notification", "tf_notification", ["event_id", "uid"])
    op.drop_column("tf_notification", "updated_at")
    op.drop_column("tf_notification", "process_uuid")
