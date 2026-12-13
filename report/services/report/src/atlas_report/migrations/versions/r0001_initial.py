"""报表平台元数据库的初始表

Revision ID: r0001
Revises:
Create Date: 2026-12-13

    rp_connection                       分析库连接（密码只存 KMS 密文）
    rp_dataset / _field / _metric       数据集：一张表 + 字段 + 指标 + 公开私有 + 表结构快照
    rp_dashboard / rp_chart / rp_filter 看板：图表只属于一个看板；筛选器
    rp_dashboard_star                   收藏

分析库里的业务数据不复制进来。不建外键，引用由代码维护；每张表带 tenant_uuid（按企业自动过滤）。
设计见 c4-model/report/design-report.html。
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "r0001"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TS = sa.DateTime(timezone=True)


def _common() -> list[sa.Column]:
    return [
        sa.Column("tenant_uuid", sa.Uuid(), nullable=False),
        sa.Column("created_at", _TS, nullable=False),
        sa.Column("updated_at", _TS, nullable=False),
    ]


def _table(
    name: str, uuid_col: str | None, *cols: sa.Column, checks: Sequence[sa.CheckConstraint] = ()
) -> None:
    constraints: list[sa.SchemaItem] = [sa.PrimaryKeyConstraint("id", name=f"pk_{name}")]
    if uuid_col:
        constraints.append(sa.UniqueConstraint(uuid_col, name=f"uq_{name}_{uuid_col}"))
    op.create_table(
        name,
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        *cols,
        *_common(),
        *constraints,
        *checks,
    )
    op.create_index(f"ix_{name}_tenant_uuid", name, ["tenant_uuid"])


def upgrade() -> None:
    _table(
        "rp_connection",
        "conn_uuid",
        sa.Column("conn_uuid", sa.Uuid(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("host", sa.Text(), nullable=False),
        sa.Column("port", sa.Integer(), nullable=False),
        sa.Column("database_name", sa.Text(), nullable=False),
        sa.Column("schema_name", sa.Text(), nullable=True),
        sa.Column("ssl_mode", sa.Text(), nullable=False, server_default="disable"),
        sa.Column("account", sa.Text(), nullable=False),
        sa.Column("password_kms", sa.Text(), nullable=False),
        sa.Column("timeout_s", sa.Integer(), nullable=False),
        sa.Column("max_concurrent", sa.Integer(), nullable=False),
        sa.Column("server_version", sa.Text(), nullable=True),
        sa.Column("writable", sa.Boolean(), nullable=True),
        sa.Column("status", sa.Text(), nullable=False, server_default="ok"),
        sa.Column("status_reason", sa.Text(), nullable=True),
        sa.Column("checked_at", _TS, nullable=True),
        sa.Column("row_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("created_by", sa.Text(), nullable=False),
        checks=[
            sa.CheckConstraint("kind IN ('postgresql','doris')", name="ck_rp_connection_kind_enum"),
            sa.CheckConstraint(
                "status IN ('ok','unreachable','auth_failed')", name="ck_rp_connection_status_enum"
            ),
        ],
    )
    op.create_index("uk_rp_connection_name", "rp_connection", ["tenant_uuid", "name"], unique=True)

    _table(
        "rp_dataset",
        "dataset_uuid",
        sa.Column("dataset_uuid", sa.Uuid(), nullable=False),
        sa.Column("conn_uuid", sa.Uuid(), nullable=False),
        sa.Column("table_name", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("visibility", sa.Text(), nullable=False, server_default="private"),
        sa.Column("time_field", sa.Text(), nullable=True),
        sa.Column("time_grain", sa.Text(), nullable=True),
        sa.Column("schema_snapshot", JSONB(), nullable=False, server_default="[]"),
        sa.Column("schema_missing", JSONB(), nullable=False, server_default="[]"),
        sa.Column("schema_added", JSONB(), nullable=False, server_default="[]"),
        sa.Column("schema_ignored", JSONB(), nullable=False, server_default="[]"),
        sa.Column("schema_checked_at", _TS, nullable=True),
        sa.Column("row_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("created_by", sa.Text(), nullable=False),
        checks=[
            sa.CheckConstraint(
                "visibility IN ('public','private')", name="ck_rp_dataset_visibility_enum"
            ),
            sa.CheckConstraint(
                "time_grain IS NULL OR time_grain IN ('day','month')",
                name="ck_rp_dataset_grain_enum",
            ),
        ],
    )
    op.create_index("uk_rp_dataset_name", "rp_dataset", ["tenant_uuid", "name"], unique=True)
    op.create_index("ix_rp_dataset_checked", "rp_dataset", ["schema_checked_at"])
    op.create_index("ix_rp_dataset_conn", "rp_dataset", ["conn_uuid"])

    _table(
        "rp_dataset_field",
        None,
        sa.Column("dataset_uuid", sa.Uuid(), nullable=False),
        sa.Column("code", sa.Text(), nullable=False),
        sa.Column("label", sa.Text(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("hidden", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("order_by", sa.Text(), nullable=True),
        sa.Column("db_type", sa.Text(), nullable=False, server_default=""),
        sa.Column("position", sa.Integer(), nullable=False, server_default="0"),
        checks=[
            sa.CheckConstraint(
                "kind IN ('time','dimension','number')", name="ck_rp_dataset_field_kind_enum"
            )
        ],
    )
    op.create_index(
        "uk_rp_dataset_field", "rp_dataset_field", ["dataset_uuid", "code"], unique=True
    )

    _table(
        "rp_dataset_metric",
        "metric_uuid",
        sa.Column("metric_uuid", sa.Uuid(), nullable=False),
        sa.Column("dataset_uuid", sa.Uuid(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("data_type", sa.Text(), nullable=False),
        sa.Column("expr", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("position", sa.Integer(), nullable=False, server_default="0"),
        checks=[
            sa.CheckConstraint(
                "data_type IN ('integer','decimal','percent')",
                name="ck_rp_dataset_metric_type_enum",
            )
        ],
    )
    op.create_index(
        "uk_rp_dataset_metric_name", "rp_dataset_metric", ["dataset_uuid", "name"], unique=True
    )

    _table(
        "rp_dashboard",
        "dashboard_uuid",
        sa.Column("dashboard_uuid", sa.Uuid(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("group_name", sa.Text(), nullable=True),
        sa.Column("owner_uid", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False, server_default="draft"),
        sa.Column("style", JSONB(), nullable=False, server_default="{}"),
        sa.Column("copied_from", sa.Uuid(), nullable=True),
        sa.Column("published_at", _TS, nullable=True),
        sa.Column("row_version", sa.Integer(), nullable=False, server_default="1"),
        checks=[
            sa.CheckConstraint(
                "status IN ('draft','published')", name="ck_rp_dashboard_status_enum"
            )
        ],
    )
    op.create_index("ix_rp_dashboard_list", "rp_dashboard", ["tenant_uuid", "status", "group_name"])

    _table(
        "rp_chart",
        "chart_uuid",
        sa.Column("chart_uuid", sa.Uuid(), nullable=False),
        sa.Column("dashboard_uuid", sa.Uuid(), nullable=False),
        sa.Column("dataset_uuid", sa.Uuid(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False, server_default=""),
        sa.Column("query", JSONB(), nullable=False),
        sa.Column("view", JSONB(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("width", sa.SmallInteger(), nullable=False, server_default="6"),
        sa.Column("height", sa.Integer(), nullable=False, server_default="270"),
        sa.Column("card_style", JSONB(), nullable=True),
        checks=[sa.CheckConstraint("width BETWEEN 1 AND 12", name="ck_rp_chart_width_range")],
    )
    op.create_index("ix_rp_chart_dataset", "rp_chart", ["dataset_uuid"])
    op.create_index("ix_rp_chart_dashboard", "rp_chart", ["dashboard_uuid"])

    _table(
        "rp_filter",
        "filter_uuid",
        sa.Column("filter_uuid", sa.Uuid(), nullable=False),
        sa.Column("dashboard_uuid", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("field_code", sa.Text(), nullable=True),
        sa.Column("props", JSONB(), nullable=False, server_default="{}"),
        sa.Column("links", JSONB(), nullable=False, server_default="{}"),
        sa.Column("position", sa.Integer(), nullable=False, server_default="0"),
        checks=[sa.CheckConstraint("kind IN ('time','dimension')", name="ck_rp_filter_kind_enum")],
    )
    op.create_index("ix_rp_filter_dashboard", "rp_filter", ["dashboard_uuid"])

    _table(
        "rp_dashboard_star",
        None,
        sa.Column("dashboard_uuid", sa.Uuid(), nullable=False),
        sa.Column("uid", sa.Text(), nullable=False),
    )
    op.create_index(
        "uk_rp_dashboard_star", "rp_dashboard_star", ["dashboard_uuid", "uid"], unique=True
    )


def downgrade() -> None:
    for name in (
        "rp_dashboard_star",
        "rp_filter",
        "rp_chart",
        "rp_dashboard",
        "rp_dataset_metric",
        "rp_dataset_field",
        "rp_dataset",
        "rp_connection",
    ):
        op.drop_table(name)
