"""数据平台元数据库的初始表

Revision ID: d0001
Revises:
Create Date: 2026-12-22

    目录    dp_source · dp_topic · dp_table · dp_table_column · dp_task · dp_task_upstream
    调度    dp_batch · dp_backfill · dp_backfill_task
    运行    dp_run · dp_run_upstream · dp_run_attempt
    发布    dp_release · dp_check_result
    出口    dp_outlet · dp_closed_tenant
    其他    dp_warehouse_account · dp_alert

不建外键，引用由代码维护。只有 dp_outlet 按企业分。
设计见 c4-model/dataplatform/design-dataplatform.html。
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "d0001"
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
    # 业务库：怎么连、密码的 KMS 密文、最近一次读清单的结果
    _table(
        "dp_source",
        _c("source_uuid", sa.Uuid()),
        _c("code", sa.Text()),
        _c("host", sa.Text()),
        _c("port", sa.Integer()),
        _c("database_name", sa.Text()),
        _c("account", sa.Text()),
        _c("password_kms", sa.Text()),
        _c("status", sa.Text()),
        _c("status_reason", sa.Text(), nullable=True),
        _c("checked_at", _TS, nullable=True),
        unique=("code", "source_uuid"),
    )

    # 主题：一组一起发布的表，最晚几点发布
    _table(
        "dp_topic",
        _c("topic_uuid", sa.Uuid()),
        _c("code", sa.Text()),
        _c("title", sa.Text()),
        _c("deadline", sa.Time()),
        unique=("code", "topic_uuid"),
    )

    # 分析库里的表
    _table(
        "dp_table",
        _c("table_uuid", sa.Uuid()),
        _c("code", sa.Text()),
        _c("layer", sa.Text()),
        _c("title", sa.Text()),
        _c("description", sa.Text()),
        _c("published", sa.Boolean()),
        _c("span", sa.Text()),
        _c("date_column", sa.Text()),
        _c("primary_key", JSONB()),
        _c("retention_months", sa.Integer(), nullable=True),
        _c("thin_after_days", sa.Integer(), nullable=True),
        unique=("code", "table_uuid"),
    )

    # 表的列：类型、中文名、单位
    _table(
        "dp_table_column",
        _c("table_uuid", sa.Uuid()),
        _c("name", sa.Text()),
        _c("type", sa.Text()),
        _c("title", sa.Text()),
        _c("unit", sa.Text(), nullable=True),
        _c("position", sa.Integer()),
    )
    op.create_index("uk_dp_table_column", "dp_table_column", ["table_uuid", "name"], unique=True)

    # 产出一张表的任务
    _table(
        "dp_task",
        _c("task_uuid", sa.Uuid()),
        _c("code", sa.Text()),
        _c("kind", sa.Text()),
        _c("table_uuid", sa.Uuid()),
        _c("topic_uuid", sa.Uuid(), nullable=True),
        _c("source_uuid", sa.Uuid(), nullable=True),
        _c("export_view", sa.Text(), nullable=True),
        _c("read_mode", sa.Text(), nullable=True),
        _c("time_column", sa.Text(), nullable=True),
        _c("reads", JSONB()),
        _c("sql_hash", sa.Text(), nullable=True),
        _c("enabled", sa.Boolean()),
        unique=("code", "table_uuid", "task_uuid"),
    )

    # 任务的上下游
    _table(
        "dp_task_upstream",
        _c("task_uuid", sa.Uuid()),
        _c("upstream_task_uuid", sa.Uuid()),
    )
    op.create_index(
        "uk_dp_task_upstream", "dp_task_upstream", ["task_uuid", "upstream_task_uuid"], unique=True
    )

    # 批次：一个业务日期的全部运行
    _table(
        "dp_batch",
        _c("batch_uuid", sa.Uuid()),
        _c("biz_date", sa.Date()),
        _c("kind", sa.Text()),
        _c("backfill_uuid", sa.Uuid(), nullable=True),
        _c("priority", sa.Integer()),
        _c("status", sa.Text()),
        _c("recounted_at", _TS, nullable=True),
        _c("finished_at", _TS, nullable=True),
        unique=("batch_uuid",),
    )
    op.create_index("ix_dp_batch_status", "dp_batch", ["status"])
    op.create_index("uk_dp_batch_backfill", "dp_batch", ["backfill_uuid", "biz_date"], unique=True)
    op.create_index(
        "uk_dp_batch_daily",
        "dp_batch",
        ["biz_date"],
        unique=True,
        postgresql_where=sa.text("kind = 'daily'"),
    )

    # 一次补数据
    _table(
        "dp_backfill",
        _c("backfill_uuid", sa.Uuid()),
        _c("date_from", sa.Date()),
        _c("date_to", sa.Date()),
        _c("next_date", sa.Date(), nullable=True),
        _c("with_downstream", sa.Boolean()),
        _c("reason", sa.Text()),
        _c("operator", sa.Text()),
        _c("status", sa.Text()),
        unique=("backfill_uuid",),
    )
    op.create_index("ix_dp_backfill_status", "dp_backfill", ["status"])

    # 这次补哪些任务
    _table(
        "dp_backfill_task",
        _c("backfill_uuid", sa.Uuid()),
        _c("task_uuid", sa.Uuid()),
    )
    op.create_index(
        "uk_dp_backfill_task", "dp_backfill_task", ["backfill_uuid", "task_uuid"], unique=True
    )

    # 运行，同时就是任务队列
    _table(
        "dp_run",
        _c("run_uuid", sa.Uuid()),
        _c("batch_uuid", sa.Uuid()),
        _c("task_uuid", sa.Uuid()),
        _c("biz_date", sa.Date()),
        _c("status", sa.Text()),
        _c("priority", sa.Integer()),
        _c("source_uuid", sa.Uuid(), nullable=True),
        _c("attempt_no", sa.Integer()),
        _c("retries", sa.Integer()),
        _c("lease_owner", sa.Text(), nullable=True),
        _c("lease_until", _TS, nullable=True),
        _c("progress_at", _TS, nullable=True),
        _c("not_before", _TS, nullable=True),
        _c("started_at", _TS, nullable=True),
        _c("finished_at", _TS, nullable=True),
        _c("failure_kind", sa.Text(), nullable=True),
        _c("error", sa.Text(), nullable=True),
        unique=("run_uuid",),
    )
    op.create_index("ix_dp_run_claim", "dp_run", ["status", "priority", "not_before"])
    op.create_index("ix_dp_run_task", "dp_run", ["task_uuid", "status"])
    op.create_index("uk_dp_run_batch_task", "dp_run", ["batch_uuid", "task_uuid"], unique=True)

    # 这条运行等哪几条
    _table(
        "dp_run_upstream",
        _c("run_uuid", sa.Uuid()),
        _c("upstream_run_uuid", sa.Uuid()),
    )
    op.create_index(
        "ix_dp_run_upstream_upstream_run_uuid", "dp_run_upstream", ["upstream_run_uuid"]
    )
    op.create_index(
        "uk_dp_run_upstream", "dp_run_upstream", ["run_uuid", "upstream_run_uuid"], unique=True
    )

    # 每领一次多一条
    _table(
        "dp_run_attempt",
        _c("attempt_uuid", sa.Uuid()),
        _c("run_uuid", sa.Uuid()),
        _c("attempt_no", sa.Integer()),
        _c("worker", sa.Text()),
        _c("staging", sa.Text(), nullable=True),
        _c("external_ref", sa.Text(), nullable=True),
        _c("rows_read", sa.BigInteger(), nullable=True),
        _c("rows_written", sa.BigInteger(), nullable=True),
        _c("borrowed_from", sa.Date(), nullable=True),
        _c("outcome", sa.Text(), nullable=True),
        _c("error", sa.Text(), nullable=True),
        _c("finished_at", _TS, nullable=True),
        unique=("attempt_uuid",),
    )
    op.create_index("uk_dp_run_attempt", "dp_run_attempt", ["run_uuid", "attempt_no"], unique=True)

    # 某张表的某一天，现在是哪次运行的结果
    _table(
        "dp_release",
        _c("release_uuid", sa.Uuid()),
        _c("table_uuid", sa.Uuid()),
        _c("biz_date", sa.Date()),
        _c("run_uuid", sa.Uuid()),
        _c("rows", sa.BigInteger()),
        _c("borrowed_from", sa.Date(), nullable=True),
        _c("released_at", _TS),
        unique=("release_uuid",),
    )
    op.create_index(
        "uk_dp_release_table_date", "dp_release", ["table_uuid", "biz_date"], unique=True
    )

    # 发布前每项检查的结果
    _table(
        "dp_check_result",
        _c("check_uuid", sa.Uuid()),
        _c("run_uuid", sa.Uuid()),
        _c("attempt_no", sa.Integer()),
        _c("code", sa.Text()),
        _c("level", sa.Text()),
        _c("passed", sa.Boolean()),
        _c("expected", sa.Numeric(), nullable=True),
        _c("actual", sa.Numeric(), nullable=True),
        _c("message", sa.Text()),
        unique=("check_uuid",),
    )
    op.create_index("ix_dp_check_result_run", "dp_check_result", ["run_uuid", "attempt_no"])

    # 企业的发布库（唯一按企业分的表）
    _table(
        "dp_outlet",
        _c("outlet_uuid", sa.Uuid()),
        _c("tenant_uuid", sa.Uuid()),
        _c("db_name", sa.Text()),
        _c("account", sa.Text()),
        _c("status", sa.Text()),
        _c("views_version", sa.Text()),
        _c("connection_uuid", sa.Uuid(), nullable=True),
        _c("registered_at", _TS, nullable=True),
        unique=("outlet_uuid", "tenant_uuid"),
    )
    op.create_index("ix_dp_outlet_status", "dp_outlet", ["status"])

    # 已关闭企业的名单
    _table(
        "dp_closed_tenant",
        _c("tenant_uuid", sa.Uuid()),
        _c("closed_at", _TS),
        _c("purge_cursor", sa.Text()),
        _c("purged_at", _TS, nullable=True),
        _c("swept_at", _TS, nullable=True),
        unique=("tenant_uuid",),
    )

    # 分析库平台账号，密码只存 KMS 密文
    _table(
        "dp_warehouse_account",
        _c("account_uuid", sa.Uuid()),
        _c("role", sa.Text()),
        _c("account", sa.Text()),
        _c("password_kms", sa.Text()),
        unique=("account_uuid", "role"),
    )

    # 告警
    _table(
        "dp_alert",
        _c("alert_uuid", sa.Uuid()),
        _c("kind", sa.Text()),
        _c("message", sa.Text()),
        _c("biz_date", sa.Date(), nullable=True),
        _c("batch_uuid", sa.Uuid(), nullable=True),
        _c("dedupe_key", sa.Text()),
        unique=("alert_uuid", "dedupe_key"),
    )
    op.create_index("ix_dp_alert_created", "dp_alert", ["created_at"])


def downgrade() -> None:
    # 逐个：建了哪些表就删哪些
    for name in (
        "dp_alert",
        "dp_warehouse_account",
        "dp_closed_tenant",
        "dp_outlet",
        "dp_check_result",
        "dp_release",
        "dp_run_attempt",
        "dp_run_upstream",
        "dp_run",
        "dp_backfill_task",
        "dp_backfill",
        "dp_batch",
        "dp_task_upstream",
        "dp_task",
        "dp_table_column",
        "dp_table",
        "dp_topic",
        "dp_source",
    ):
        op.drop_table(name)
