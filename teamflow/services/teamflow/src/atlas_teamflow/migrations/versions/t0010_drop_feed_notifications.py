"""drop_feed_notifications：删掉存量的「动态」通知

通知只留要人处理的事（等你评审、被退回、退回后重做）。以前给每一步的「开始了」、流程的「已完成」
也发了通知，铃铛上积了几十条（TeamFlow 走查 2026-12-16 #6）：按它们的来源事件删掉，事件本身留着，
在流程的「记录」里照样看得到。

Revision ID: t0010
Revises: t0009
Create Date: 2026-12-19
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "t0010"
down_revision: str | Sequence[str] | None = "t0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        DELETE FROM tf_notification n
        USING tf_process_event e
        WHERE n.event_id = e.id
          AND (
            e.type = 'process.completed'
            OR (e.type = 'node.started' AND COALESCE((e.data ->> 'round')::int, 1) <= 1)
          )
        """
    )


def downgrade() -> None:
    # 删掉的是动态，不还原
    pass
