"""告警规则改成查数据视图、监控指标（agent-platform/doc/design/data-views-design.html）

Revision ID: a0008
Revises: a0007
Create Date: 2026-12-31

    规则    mon_rule · mon_rule_version · mon_rule_progress，平台和各企业共用
    告警    mon_biz_alert 加上按哪个引擎、哪一版、哪几个视图算的，以及查出来的那一行
    渠道    mon_biz_channel 加上邮件地址、平台运维群
    换过来  mon_config、mon_channel、mon_biz_rule 记下是什么时候换的

只加不删：发布的时候旧版还在写原来的表。换规则由定时任务做，原来的表下一版删。
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "a0008"
down_revision: str | Sequence[str] | None = "a0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TS = sa.DateTime(timezone=True)

_TABLES = ("mon_rule", "mon_rule_version", "mon_rule_progress")
_ADOPTED = ("mon_config", "mon_channel", "mon_biz_rule")
_RELAXED = ("category", "value", "about", "data_date", "started_on")
_NOTHING = sa.text("'[]'::jsonb")


def _c(name: str, kind: Any, *, nullable: bool = False) -> sa.Column[Any]:
    return sa.Column(name, kind, nullable=nullable)


def _d(name: str, kind: Any, default: Any) -> sa.Column[Any]:
    return sa.Column(name, kind, server_default=default, nullable=False)


def _table(name: str, *cols: sa.Column[Any] | sa.UniqueConstraint, unique: str) -> None:
    op.create_table(
        name,
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        _c("tenant_uuid", sa.Uuid()),
        *cols,
        _c("created_at", _TS),
        _c("updated_at", _TS),
        sa.PrimaryKeyConstraint("id", name=f"pk_{name}"),
        sa.UniqueConstraint(unique, name=f"uq_{name}_{unique}"),
    )
    op.create_index(f"ix_{name}_tenant_uuid", name, ["tenant_uuid"])


def upgrade() -> None:
    _table(
        "mon_rule",
        _c("rule_uuid", sa.Uuid()),
        _c("name", sa.Text()),
        _c("engine", sa.Text()),
        _c("builtin_code", sa.Text(), nullable=True),
        _c("default_digest", sa.Text(), nullable=True),
        _c("state", sa.Text()),
        _c("views", sa.Text()),
        _c("live_views", sa.Text()),
        _c("live_version", sa.Integer(), nullable=True),
        _c("draft", JSONB(), nullable=True),
        _c("revision", sa.Integer()),
        _c("trouble", sa.Text(), nullable=True),
        _c("trouble_text", JSONB(), nullable=True),
        _c("updated_by", sa.Text()),
        _c("updated_by_uid", sa.Text()),
        _c("edited_at", _TS),
        sa.UniqueConstraint("tenant_uuid", "name", name="uk_mon_rule_name"),
        sa.UniqueConstraint("tenant_uuid", "builtin_code", name="uk_mon_rule_builtin"),
        unique="rule_uuid",
    )
    op.create_index("ix_mon_rule_engine_state", "mon_rule", ["engine", "state"])

    _table(
        "mon_rule_version",
        _c("version_uuid", sa.Uuid()),
        _c("rule_uuid", sa.Uuid()),
        _c("version", sa.Integer()),
        _c("definition", JSONB()),
        _c("views", sa.Text()),
        _c("summary", sa.Text()),
        _c("summary_text", JSONB(), nullable=True),
        _c("author", sa.Text()),
        _c("author_uid", sa.Text()),
        sa.UniqueConstraint("rule_uuid", "version", name="uk_mon_rule_version"),
        unique="version_uuid",
    )

    _table(
        "mon_rule_progress",
        _c("rule_uuid", sa.Uuid()),
        _c("views", sa.Text()),
        _c("data_until", _TS, nullable=True),
        _c("evaluated_at", _TS, nullable=True),
        _c("leased_until", _TS, nullable=True),
        _c("next_try_at", _TS, nullable=True),
        _c("failures", sa.Integer()),
        _c("error", sa.Text(), nullable=True),
        _c("error_text", JSONB(), nullable=True),
        unique="rule_uuid",
    )
    op.create_index("ix_mon_rule_progress_views", "mon_rule_progress", ["views", "evaluated_at"])

    for column in (
        _d("engine", sa.Text(), "sql"),
        _d("views", sa.Text(), "-"),
        _d("version", sa.Integer(), "0"),
        _d("hits", JSONB(), _NOTHING),
        _d("row", JSONB(), sa.text("'{}'::jsonb")),
        _d("trace", JSONB(), _NOTHING),
        _c("data_until", _TS, nullable=True),
        _d("suppressed", sa.Boolean(), sa.false()),
        _d("silence_ids", JSONB(), _NOTHING),
        _d("told_hits", JSONB(), _NOTHING),
    ):
        op.add_column("mon_biz_alert", column)
    for name in _RELAXED:
        op.alter_column("mon_biz_alert", name, nullable=True)

    op.add_column("mon_biz_channel", _d("fixed", sa.Boolean(), sa.false()))
    op.add_column("mon_biz_channel", _d("addresses", JSONB(), _NOTHING))
    op.alter_column("mon_biz_channel", "bot_uuid", nullable=True)

    for name in _ADOPTED:
        op.add_column(name, _c("adopted_at", _TS, nullable=True))


def downgrade() -> None:
    for name in reversed(_ADOPTED):
        op.drop_column(name, "adopted_at")
    for column in ("addresses", "fixed"):
        op.drop_column("mon_biz_channel", column)
    for column in (
        "told_hits",
        "silence_ids",
        "suppressed",
        "data_until",
        "trace",
        "row",
        "hits",
        "version",
        "views",
        "engine",
    ):
        op.drop_column("mon_biz_alert", column)
    for name in reversed(_TABLES):
        op.drop_table(name)
