"""清掉智能体配置里旧的默认摘要模型（Demo 式代码排查 2026-12-17 #1）

Revision ID: 0056_clear_legacy_summarizer
Revises: 0055_agent_draft_rev
Create Date: 2026-12-19

旧版编辑器给每个新建的智能体写进 compaction.summarizer_model = "claude-haiku-4-5"，这不是用户的
选择，引擎一直按「没设置」（用智能体自己的模型）处理，靠一个魔法值比较。这里把它改写成 ""，
含义不变，之后引擎不再认这个值。

agent_version.spec 和 agent.draft_spec 都改，子智能体（subagents[].compaction）一并改。
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from typing import Any

import sqlalchemy as sa
from alembic import op
from atlas_agent.db.migration_types import JSON_COL, JSON_COL_NULLABLE

revision: str = "0056_clear_legacy_summarizer"
down_revision: str | Sequence[str] | None = "0055_agent_draft_rev"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_LEGACY = "claude-haiku-4-5"


def _cleared(spec: Any) -> dict[str, Any] | None:
    """→ 改过的 spec；没有要改的返回 None。"""
    if isinstance(spec, str):
        spec = json.loads(spec)
    if not isinstance(spec, dict):
        return None
    changed = False
    for owner in (spec, *(s for s in spec.get("subagents") or [] if isinstance(s, dict))):
        comp = owner.get("compaction")
        if isinstance(comp, dict) and comp.get("summarizer_model") == _LEGACY:
            comp["summarizer_model"] = ""
            changed = True
    return spec if changed else None


def _rewrite(table: str, key: str, column: str, col_type: Any) -> None:
    bind = op.get_bind()
    rows = bind.execute(
        sa.text(f"SELECT {key}, {column} FROM {table} WHERE CAST({column} AS TEXT) LIKE :legacy"),
        {"legacy": f"%{_LEGACY}%"},
    ).all()
    update = sa.text(f"UPDATE {table} SET {column} = :spec WHERE {key} = :id").bindparams(
        sa.bindparam("spec", type_=col_type)
    )
    for row_id, spec in rows:
        if (fixed := _cleared(spec)) is not None:
            bind.execute(update, {"id": row_id, "spec": fixed})


def upgrade() -> None:
    _rewrite("agent_version", "id", "spec", JSON_COL)
    _rewrite("agent", "id", "draft_spec", JSON_COL_NULLABLE)


def downgrade() -> None:
    # 改写前后含义相同，不还原
    pass
