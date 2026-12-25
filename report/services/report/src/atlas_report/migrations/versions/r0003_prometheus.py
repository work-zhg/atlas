"""数据集能从指标库（Prometheus）建；数据集和看板能由系统预置

Revision ID: r0003
Revises: r0002
Create Date: 2026-12-25

    rp_connection       多一种库 prometheus；它可以不登录，所以密码能为空
    rp_dataset          source 从表建 / 从 PromQL 建；粒度多一个 minute；preset 系统预置的编码
    rp_dataset_metric   rollup 几条线怎么合成一个数（只有 PromQL 的有）；类型多一个 bytes
    rp_dashboard        preset 系统预置的编码

存量的数据集都是从表建的，行为不变。
★ 回退：先删掉预置的看板、指标库的数据集和连接（老代码不认识它们）；类型是字节数的指标改成小数。
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "r0003"
down_revision: str | Sequence[str] | None = "r0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _check(table: str, name: str, condition: str) -> None:
    op.drop_constraint(f"ck_{table}_{name}", table, type_="check")
    op.create_check_constraint(f"ck_{table}_{name}", table, condition)


def upgrade() -> None:
    _check("rp_connection", "kind_enum", "kind IN ('postgresql','doris','starrocks','prometheus')")
    _check(
        "rp_connection",
        "password",
        "password_kms IS NOT NULL OR status = 'revoked' OR kind = 'prometheus'",
    )
    op.add_column(
        "rp_dataset", sa.Column("source", sa.String(16), nullable=False, server_default="table")
    )
    op.create_check_constraint(
        "ck_rp_dataset_source_enum", "rp_dataset", "source IN ('table','promql')"
    )
    _check(
        "rp_dataset", "grain_enum", "time_grain IS NULL OR time_grain IN ('minute','day','month')"
    )
    op.add_column("rp_dataset_metric", sa.Column("rollup", sa.String(8), nullable=True))
    op.create_check_constraint(
        "ck_rp_dataset_metric_rollup_enum",
        "rp_dataset_metric",
        "rollup IS NULL OR rollup IN ('max','avg','sum')",
    )
    _check("rp_dataset_metric", "type_enum", "data_type IN ('integer','decimal','percent','bytes')")
    # 逐个：两张表各加一列
    for table in ("rp_dataset", "rp_dashboard"):
        op.add_column(table, sa.Column("preset", sa.String(64), nullable=True))
        op.create_index(f"uk_{table}_preset", table, ["tenant_uuid", "preset"], unique=True)


def downgrade() -> None:
    op.execute(
        "DELETE FROM rp_dashboard_star WHERE dashboard_uuid IN"
        " (SELECT dashboard_uuid FROM rp_dashboard WHERE preset IS NOT NULL)"
    )
    # 逐个：先删看板里的，再删看板
    for table in ("rp_filter", "rp_chart"):
        op.execute(
            f"DELETE FROM {table} WHERE dashboard_uuid IN"
            " (SELECT dashboard_uuid FROM rp_dashboard WHERE preset IS NOT NULL)"
        )
    op.execute("DELETE FROM rp_dashboard WHERE preset IS NOT NULL")
    for table in ("rp_dataset_metric", "rp_dataset_field"):
        op.execute(
            f"DELETE FROM {table} WHERE dataset_uuid IN"
            " (SELECT dataset_uuid FROM rp_dataset WHERE source = 'promql')"
        )
    op.execute("DELETE FROM rp_dataset WHERE source = 'promql'")
    op.execute("DELETE FROM rp_connection WHERE kind = 'prometheus'")
    op.execute("UPDATE rp_dataset_metric SET data_type = 'decimal' WHERE data_type = 'bytes'")
    for table in ("rp_dashboard", "rp_dataset"):
        op.drop_index(f"uk_{table}_preset", table_name=table)
        op.drop_column(table, "preset")
    _check("rp_dataset_metric", "type_enum", "data_type IN ('integer','decimal','percent')")
    op.drop_constraint("ck_rp_dataset_metric_rollup_enum", "rp_dataset_metric", type_="check")
    op.drop_column("rp_dataset_metric", "rollup")
    _check("rp_dataset", "grain_enum", "time_grain IS NULL OR time_grain IN ('day','month')")
    op.drop_constraint("ck_rp_dataset_source_enum", "rp_dataset", type_="check")
    op.drop_column("rp_dataset", "source")
    _check("rp_connection", "password", "password_kms IS NOT NULL OR status = 'revoked'")
    _check("rp_connection", "kind_enum", "kind IN ('postgresql','doris','starrocks')")
