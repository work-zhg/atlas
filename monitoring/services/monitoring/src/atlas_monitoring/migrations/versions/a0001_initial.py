"""监控告警库的初始表

Revision ID: a0001
Revises:
Create Date: 2026-12-24

    告警配置  mon_config · mon_config_version
    指标      mon_metric
    下发      mon_release
    告警      mon_alert
    通知      mon_channel · mon_message · mon_delivery

不建外键，引用由代码维护。没有一张表按企业分：告警配置归平台方。
设计见 c4-model/monitoring/design-monitoring.html。
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "a0001"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TS = sa.DateTime(timezone=True)


def _c(name: str, kind: Any, *, nullable: bool = False) -> sa.Column[Any]:
    return sa.Column(name, kind, nullable=nullable)


def _table(name: str, *cols: sa.Column[Any], unique: Sequence[str] = ()) -> None:
    op.create_table(
        name,
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        *cols,
        _c("created_at", _TS),
        _c("updated_at", _TS),
        sa.PrimaryKeyConstraint("id", name=f"pk_{name}"),
        *(sa.UniqueConstraint(u, name=f"uq_{name}_{u}") for u in unique),
    )


def upgrade() -> None:
    _table(
        "mon_config",
        _c("config_uuid", sa.Uuid()),
        _c("name", sa.Text()),
        _c("state", sa.Text()),
        _c("live_version", sa.Integer(), nullable=True),
        _c("draft", JSONB(), nullable=True),
        _c("updated_by", sa.Text()),
        unique=("config_uuid", "name"),
    )

    _table(
        "mon_config_version",
        _c("config_uuid", sa.Uuid()),
        _c("version", sa.Integer()),
        _c("definition", JSONB()),
        _c("summary", sa.Text()),
        _c("author", sa.Text()),
    )
    op.create_index(
        "uk_mon_config_version", "mon_config_version", ["config_uuid", "version"], unique=True
    )

    _table(
        "mon_metric",
        _c("config_uuid", sa.Uuid()),
        _c("name", sa.Text()),
        _c("version", sa.Integer()),
        _c("spec", JSONB()),
        _c("next_run_at", _TS),
        _c("running_until", _TS, nullable=True),
        _c("last_run_at", _TS, nullable=True),
        _c("ok_at", _TS, nullable=True),
        _c("failures", sa.Integer()),
        _c("error", sa.Text(), nullable=True),
        _c("elapsed_ms", sa.Integer(), nullable=True),
        _c("data_at", _TS, nullable=True),
        _c("series", sa.Integer()),
        _c("rows", JSONB()),
        unique=("config_uuid",),
    )
    op.create_index("ix_mon_metric_next_run_at", "mon_metric", ["next_run_at"])

    _table(
        "mon_release",
        _c("release_uuid", sa.Uuid()),
        _c("config_uuid", sa.Uuid()),
        _c("action", sa.Text()),
        _c("status", sa.Text()),
        _c("revision", sa.Text()),
        _c("before", JSONB()),
        _c("author", sa.Text()),
        _c("reason", sa.Text(), nullable=True),
        _c("finished_at", _TS, nullable=True),
        _c("lock", sa.Text(), nullable=True),
        unique=("lock", "release_uuid"),
    )
    op.create_index("ix_mon_release_config_uuid", "mon_release", ["config_uuid"])

    _table(
        "mon_alert",
        _c("alert_uuid", sa.Uuid()),
        _c("kind", sa.Text()),
        _c("name", sa.Text()),
        _c("config_uuid", sa.Uuid(), nullable=True),
        _c("rule_id", sa.Text(), nullable=True),
        _c("labels", JSONB()),
        _c("values", JSONB()),
        _c("summary", sa.Text()),
        _c("open_key", sa.Text(), nullable=True),
        _c("started_at", _TS),
        _c("resolved_at", _TS, nullable=True),
        _c("ended_at", _TS, nullable=True),
        _c("silenced_until", _TS, nullable=True),
        _c("silenced_by", sa.Text(), nullable=True),
        _c("silence_reason", sa.Text(), nullable=True),
        _c("silence_id", sa.Text(), nullable=True),
        _c("recovery_told", sa.Boolean()),
        unique=("alert_uuid", "open_key"),
    )
    op.create_index("ix_mon_alert_started_at", "mon_alert", ["started_at"])
    op.create_index("ix_mon_alert_ended_at", "mon_alert", ["ended_at"])
    op.create_index("ix_mon_alert_config_started", "mon_alert", ["config_uuid", "started_at"])

    _table(
        "mon_channel",
        _c("channel_uuid", sa.Uuid()),
        _c("name", sa.Text()),
        _c("kind", sa.Text()),
        _c("bot_format", sa.Text(), nullable=True),
        _c("url_kms", sa.Text(), nullable=True),
        _c("url_hint", sa.Text()),
        _c("addresses", JSONB()),
        _c("fixed", sa.Boolean()),
        _c("last_sent_at", _TS, nullable=True),
        _c("failures", sa.Integer()),
        _c("last_error", sa.Text(), nullable=True),
        unique=("channel_uuid", "name"),
    )

    _table(
        "mon_message",
        _c("message_uuid", sa.Uuid()),
        _c("channel_uuid", sa.Uuid()),
        _c("channel_name", sa.Text()),
        _c("config_uuid", sa.Uuid()),
        _c("level", sa.Text()),
        _c("recovery", sa.Boolean()),
        _c("title", sa.Text()),
        _c("body", sa.Text()),
        _c("objects", sa.Integer()),
        _c("status", sa.Text()),
        _c("attempts", sa.Integer()),
        _c("next_try_at", _TS),
        _c("sent_at", _TS, nullable=True),
        _c("error", sa.Text(), nullable=True),
        unique=("message_uuid",),
    )
    op.create_index("ix_mon_message_status_next", "mon_message", ["status", "next_try_at"])
    op.create_index("ix_mon_message_config_uuid", "mon_message", ["config_uuid"])

    _table(
        "mon_delivery",
        _c("alert_uuid", sa.Uuid()),
        _c("route_key", sa.Text()),
        _c("channel_uuid", sa.Uuid()),
        _c("level", sa.Text()),
        _c("last_at", _TS),
    )
    op.create_index("uk_mon_delivery", "mon_delivery", ["alert_uuid", "route_key"], unique=True)


def downgrade() -> None:
    for name in (
        "mon_delivery",
        "mon_message",
        "mon_channel",
        "mon_alert",
        "mon_release",
        "mon_metric",
        "mon_config_version",
        "mon_config",
    ):
        op.drop_table(name)
