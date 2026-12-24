"""智能体的模型参数改成 key-value（params），去掉固定的 effort / thinking / temperature

Revision ID: 0058_model_params
Revises: 0057_credential_site_refs
Create Date: 2026-12-20

模型参数改成按模型平台登记的 key-value 传（模型网关 shared/params.py）：智能体配置里的
model.effort / model.thinking / model.temperature 搬进 model.params，只留用户设过的：

    thinking  auto → 不写（由模型平台按登记补，迁移 m0007 给存量模型登记的默认值就是原来的「按需」）
              adaptive / off → params.thinking
    effort    None → 不写（同上，默认 high）；其余 → params.effort
    temperature None → 不写；其余 → params.temperature

agent_version.spec 和 agent.draft_spec 都改，子智能体（subagents[].model）一并改。
回退：params 里的 thinking / effort / temperature 搬回原字段（budget 回成 auto），别的 key 丢掉。
"""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from typing import Any

import sqlalchemy as sa
from alembic import op
from atlas_agent.db.migration_types import JSON_COL, JSON_COL_NULLABLE

revision: str = "0058_model_params"
down_revision: str | Sequence[str] | None = "0057_credential_site_refs"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_LEGACY = ("effort", "thinking", "temperature")


def _to_params(model: dict[str, Any]) -> bool:
    if not any(k in model for k in _LEGACY):
        return False
    params = dict(model.get("params") or {})
    thinking = model.pop("thinking", None)
    if thinking in ("adaptive", "off"):
        params.setdefault("thinking", thinking)
    effort = model.pop("effort", None)
    if effort is not None:
        params.setdefault("effort", effort)
    temperature = model.pop("temperature", None)
    if temperature is not None:
        params.setdefault("temperature", temperature)
    model["params"] = params
    return True


def _from_params(model: dict[str, Any]) -> bool:
    if "params" not in model:
        return False
    params = model.pop("params") or {}
    thinking = params.get("thinking")
    model["thinking"] = thinking if thinking in ("adaptive", "off") else "auto"
    model["effort"] = params.get("effort")
    model["temperature"] = params.get("temperature")
    return True


def _models(spec: dict[str, Any]) -> list[dict[str, Any]]:
    owners = [spec, *(s for s in spec.get("subagents") or [] if isinstance(s, dict))]
    return [o["model"] for o in owners if isinstance(o.get("model"), dict)]


def _rewrite(
    table: str, column: str, col_type: Any, change: Callable[[dict[str, Any]], bool]
) -> None:
    bind = op.get_bind()
    rows = bind.execute(sa.text(f"SELECT id, {column} FROM {table}")).all()
    update = sa.text(f"UPDATE {table} SET {column} = :spec WHERE id = :id").bindparams(
        sa.bindparam("spec", type_=col_type)
    )
    for row_id, spec in rows:
        if isinstance(spec, str):
            spec = json.loads(spec)
        if not isinstance(spec, dict):
            continue
        changed = [change(m) for m in _models(spec)]
        if any(changed):
            bind.execute(update, {"id": row_id, "spec": spec})


def upgrade() -> None:
    _rewrite("agent_version", "spec", JSON_COL, _to_params)
    _rewrite("agent", "draft_spec", JSON_COL_NULLABLE, _to_params)


def downgrade() -> None:
    _rewrite("agent_version", "spec", JSON_COL, _from_params)
    _rewrite("agent", "draft_spec", JSON_COL_NULLABLE, _from_params)
