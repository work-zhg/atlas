"""业务告警：每家企业自己的规则、告警、通知渠道（agent-platform/doc/design/monitoring-tenant-design.html）

Revision ID: a0007
Revises: a0006
Create Date: 2026-12-30

    指标目录          mon_biz_catalog，数据平台推来的，不分企业
    分析库只读账号    mon_biz_source，一家企业一行，也记着算到哪一次了
    规则              mon_biz_rule · mon_biz_rule_version
    告警              mon_biz_alert
    通知              mon_biz_channel · mon_biz_notice · mon_biz_message

原来的表都是平台告警，不动。平台规则去掉了「写 SQL」：用 SQL 写的停用，内容留着；
mon_metric 不再写，下一版删。
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "a0007"
down_revision: str | Sequence[str] | None = "a0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TS = sa.DateTime(timezone=True)

_TABLES = (
    "mon_biz_catalog",
    "mon_biz_source",
    "mon_biz_rule",
    "mon_biz_rule_version",
    "mon_biz_channel",
    "mon_biz_alert",
    "mon_biz_notice",
    "mon_biz_message",
)


def _c(name: str, kind: Any, *, nullable: bool = False) -> sa.Column[Any]:
    return sa.Column(name, kind, nullable=nullable)


def _table(name: str, *cols: sa.Column[Any] | sa.UniqueConstraint, unique: Sequence[str]) -> None:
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
        "mon_biz_catalog",
        _c("provider", sa.Text()),
        _c("content", JSONB()),
        unique=("provider",),
    )

    _table(
        "mon_biz_source",
        _c("source_uuid", sa.Uuid()),
        _c("tenant_uuid", sa.Uuid()),
        _c("provider", sa.Text()),
        _c("host", sa.Text()),
        _c("port", sa.Integer()),
        _c("database", sa.Text()),
        _c("account", sa.Text()),
        _c("password_kms", sa.Text()),
        _c("rules_revision", sa.Integer()),
        _c("seen_revision", sa.Integer()),
        _c("data_version", sa.Text(), nullable=True),
        _c("data_dates", JSONB()),
        _c("evaluated_at", _TS, nullable=True),
        _c("leased_until", _TS, nullable=True),
        _c("next_try_at", _TS, nullable=True),
        _c("failures", sa.Integer()),
        _c("error", sa.Text(), nullable=True),
        _c("error_text", JSONB(), nullable=True),
        unique=(
            "source_uuid",
            "tenant_uuid",
        ),
    )

    _table(
        "mon_biz_rule",
        _c("rule_uuid", sa.Uuid()),
        _c("name", sa.Text()),
        _c("state", sa.Text()),
        _c("category", sa.Text()),
        _c("draft_category", sa.Text(), nullable=True),
        _c("live_version", sa.Integer(), nullable=True),
        _c("draft", JSONB(), nullable=True),
        _c("revision", sa.Integer()),
        _c("updated_by", sa.Text()),
        _c("updated_by_uid", sa.Text()),
        _c("edited_at", _TS),
        _c("objects", sa.Integer()),
        _c("trouble", sa.Text(), nullable=True),
        _c("trouble_text", JSONB(), nullable=True),
        _c("tenant_uuid", sa.Uuid()),
        sa.UniqueConstraint("tenant_uuid", "name", name="uk_mon_biz_rule_name"),
        unique=("rule_uuid",),
    )
    op.create_index("ix_mon_biz_rule_tenant_uuid", "mon_biz_rule", ["tenant_uuid"])

    _table(
        "mon_biz_rule_version",
        _c("version_uuid", sa.Uuid()),
        _c("rule_uuid", sa.Uuid()),
        _c("version", sa.Integer()),
        _c("definition", JSONB()),
        _c("summary", sa.Text()),
        _c("summary_text", JSONB(), nullable=True),
        _c("author", sa.Text()),
        _c("author_uid", sa.Text()),
        _c("tenant_uuid", sa.Uuid()),
        sa.UniqueConstraint("rule_uuid", "version", name="uk_mon_biz_rule_version"),
        unique=("version_uuid",),
    )
    op.create_index("ix_mon_biz_rule_version_tenant_uuid", "mon_biz_rule_version", ["tenant_uuid"])

    _table(
        "mon_biz_channel",
        _c("channel_uuid", sa.Uuid()),
        _c("name", sa.Text()),
        _c("kind", sa.Text()),
        _c("bot_uuid", sa.Uuid()),
        _c("people", JSONB()),
        sa.Column("locale", sa.Text(), nullable=False, server_default=sa.text("'zh-CN'")),
        _c("updated_by", sa.Text()),
        _c("last_sent_at", _TS, nullable=True),
        _c("failures", sa.Integer()),
        _c("last_error", sa.Text(), nullable=True),
        _c("last_error_text", JSONB(), nullable=True),
        _c("tenant_uuid", sa.Uuid()),
        sa.UniqueConstraint("tenant_uuid", "name", name="uk_mon_biz_channel_name"),
        unique=("channel_uuid",),
    )
    op.create_index("ix_mon_biz_channel_tenant_uuid", "mon_biz_channel", ["tenant_uuid"])

    _table(
        "mon_biz_alert",
        _c("alert_uuid", sa.Uuid()),
        _c("rule_uuid", sa.Uuid()),
        _c("rule_name", sa.Text()),
        _c("category", sa.Text()),
        _c("object_key", sa.Text()),
        _c("object_name", sa.Text()),
        _c("open_key", sa.Text(), nullable=True),
        _c("level", sa.Text()),
        _c("value", sa.Float()),
        _c("ended_value", sa.Float(), nullable=True),
        _c("about", JSONB()),
        _c("data_date", sa.Date()),
        _c("started_on", sa.Date()),
        _c("started_at", _TS),
        _c("ended_at", _TS, nullable=True),
        _c("end_reason", sa.Text(), nullable=True),
        _c("silenced_until", _TS, nullable=True),
        _c("silenced_by", sa.Text(), nullable=True),
        _c("silence_reason", sa.Text(), nullable=True),
        _c("silenced_level", sa.Text(), nullable=True),
        _c("told_level", sa.Text(), nullable=True),
        _c("told_on", sa.Date(), nullable=True),
        _c("reminders", sa.Integer()),
        _c("tell_at", _TS, nullable=True),
        _c("tenant_uuid", sa.Uuid()),
        unique=(
            "alert_uuid",
            "open_key",
        ),
    )
    op.create_index("ix_mon_biz_alert_rule", "mon_biz_alert", ["rule_uuid", "started_at"])
    op.create_index("ix_mon_biz_alert_tell", "mon_biz_alert", ["tell_at"])
    op.create_index("ix_mon_biz_alert_tenant_ended", "mon_biz_alert", ["tenant_uuid", "ended_at"])
    op.create_index("ix_mon_biz_alert_tenant_uuid", "mon_biz_alert", ["tenant_uuid"])

    _table(
        "mon_biz_notice",
        _c("notice_uuid", sa.Uuid()),
        _c("alert_uuid", sa.Uuid()),
        _c("channel_uuid", sa.Uuid()),
        _c("channel_name", sa.Text()),
        _c("kind", sa.Text()),
        _c("level", sa.Text()),
        _c("message_uuid", sa.Uuid(), nullable=True),
        _c("tenant_uuid", sa.Uuid()),
        unique=("notice_uuid",),
    )
    op.create_index("ix_mon_biz_notice_alert", "mon_biz_notice", ["alert_uuid", "id"])
    op.create_index("ix_mon_biz_notice_message_uuid", "mon_biz_notice", ["message_uuid"])
    op.create_index("ix_mon_biz_notice_tenant_uuid", "mon_biz_notice", ["tenant_uuid"])

    _table(
        "mon_biz_message",
        _c("rule_uuid", sa.Uuid(), nullable=True),
        _c("combined", sa.Boolean()),
        _c("tenant_uuid", sa.Uuid()),
        _c("message_uuid", sa.Uuid()),
        _c("channel_uuid", sa.Uuid()),
        _c("channel_name", sa.Text()),
        _c("level", sa.Text()),
        _c("recovery", sa.Boolean()),
        _c("title", sa.Text()),
        _c("body", sa.Text()),
        _c("title_text", JSONB(), nullable=True),
        _c("body_text", JSONB(), nullable=True),
        _c("objects", sa.Integer()),
        _c("status", sa.Text()),
        _c("attempts", sa.Integer()),
        _c("round", sa.Integer()),
        _c("next_try_at", _TS),
        _c("sent_at", _TS, nullable=True),
        _c("error", sa.Text(), nullable=True),
        _c("error_text", JSONB(), nullable=True),
        unique=("message_uuid",),
    )
    op.create_index("ix_mon_biz_message_status_next", "mon_biz_message", ["status", "next_try_at"])
    op.create_index(
        "ix_mon_biz_message_tenant_created", "mon_biz_message", ["tenant_uuid", "created_at"]
    )
    op.create_index("ix_mon_biz_message_tenant_uuid", "mon_biz_message", ["tenant_uuid"])

    op.execute(
        "UPDATE mon_config SET state = 'off' WHERE state = 'on' AND EXISTS ("
        "SELECT 1 FROM mon_config_version v WHERE v.config_uuid = mon_config.config_uuid "
        "AND v.version = mon_config.live_version AND v.definition ->> 'source' = 'sql')"
    )


def downgrade() -> None:
    for table in reversed(_TABLES):
        op.drop_table(table)
