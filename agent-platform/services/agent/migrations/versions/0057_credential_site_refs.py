"""凭据「用于哪些网站」改成结构化：{source, ref}（Demo 式代码排查 2026-12-17 #9）

Revision ID: 0057_credential_site_refs
Revises: 0056_clear_legacy_summarizer
Create Date: 2026-12-19

以前 credential.sites 里每项是拼了前缀的字符串，代码靠 startswith 判断来源：

    github / gitlab / gitee    常见站点      → {"source": "builtin",  "ref": "github"}
    coderepo:<实例 id>          coderepo 实例 → {"source": "coderepo", "ref": "<实例 id>"}
    h:<主机>[:<端口>]           其他地址      → {"source": "custom",   "ref": "<主机>[:<端口>]"}

★ 只有这里还认旧前缀（一次性转换）。已经是新格式的项原样保留，重复跑没关系。
"""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from typing import Any

import sqlalchemy as sa
from alembic import op
from atlas_agent.db.migration_types import JSON_COL

revision: str = "0057_credential_site_refs"
down_revision: str | Sequence[str] | None = "0056_clear_legacy_summarizer"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_PREFIXES = (("coderepo:", "coderepo"), ("h:", "custom"))


def _structured(item: Any) -> dict[str, str]:
    if isinstance(item, dict):
        return item
    text = str(item)
    for prefix, source in _PREFIXES:
        if text.startswith(prefix):
            return {"source": source, "ref": text.removeprefix(prefix)}
    return {"source": "builtin", "ref": text}


def _flat(item: Any) -> str:
    if not isinstance(item, dict):
        return str(item)
    prefix = {source: prefix for prefix, source in _PREFIXES}.get(item.get("source"), "")
    return f"{prefix}{item.get('ref', '')}"


def _rewrite(convert: Callable[[Any], Any]) -> None:
    bind = op.get_bind()
    rows = bind.execute(sa.text("SELECT id, sites FROM credential")).all()
    update = sa.text("UPDATE credential SET sites = :sites WHERE id = :id").bindparams(
        sa.bindparam("sites", type_=JSON_COL)
    )
    for row_id, sites in rows:
        if isinstance(sites, str):  # 没有 JSON 类型的库读出来是文本
            sites = json.loads(sites)
        if not sites:
            continue
        new = [convert(x) for x in sites]
        if new != sites:
            bind.execute(update, {"id": row_id, "sites": new})


def upgrade() -> None:
    _rewrite(_structured)


def downgrade() -> None:
    _rewrite(_flat)
