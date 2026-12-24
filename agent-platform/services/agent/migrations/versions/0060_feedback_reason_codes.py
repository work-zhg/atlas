"""「没帮助」的原因从界面上的字改成编码

Revision ID: 0060_feedback_reason_codes
Revises: 0059_drop_model_catalog_flags
Create Date: 2026-12-24

原先存的是界面上的字：改一个字，历史数据就分成两类。对不上的（更早的写法）保留原文。

回退：编码换回那时的字。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

import sqlalchemy as sa
from alembic import op
from atlas_agent.db.migration_types import JSON_COL

revision: str = "0060_feedback_reason_codes"
down_revision: str | Sequence[str] | None = "0059_drop_model_catalog_flags"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_CODES = {
    "内容不准确": "inaccurate",
    "没理解我的意思": "misunderstood",
    "太啰嗦": "verbose",
    "操作有误": "wrong_action",
    "其他": "other",
}

_feedback = sa.table(
    "message_feedback", sa.column("id", sa.BigInteger), sa.column("reasons", JSON_COL)
)


def _replace(names: Mapping[str, str]) -> None:
    bind = op.get_bind()
    rows = bind.execute(sa.select(_feedback.c.id, _feedback.c.reasons)).all()
    changed = [
        {"row_id": row_id, "new": [names.get(r, r) for r in reasons]}
        for row_id, reasons in rows
        if any(r in names for r in reasons or ())
    ]
    if changed:
        bind.execute(
            sa.update(_feedback)
            .where(_feedback.c.id == sa.bindparam("row_id"))
            .values(reasons=sa.bindparam("new", type_=JSON_COL)),
            changed,
        )


def upgrade() -> None:
    _replace(_CODES)


def downgrade() -> None:
    _replace({code: text for text, code in _CODES.items()})
