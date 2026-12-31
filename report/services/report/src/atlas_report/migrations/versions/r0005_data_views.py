"""数据集改成写 SQL：数据视图、自有数据源、监控指标三种来源

Revision ID: r0005
Revises: r0004
Create Date: 2026-12-31

    rp_dataset          origin 数据从哪来；query_text 数据集的 SQL，PromQL 的为空；
                        views 用到的数据视图；数据视图和监控指标不经过数据源，所以 conn_uuid 能为空
    rp_dataset_metric   unit 单位

存量数据集在这里换成等价的 SQL，字段、指标、时间粒度都不动，看板不用重做：
平台登记的分析库换成数据视图（表名就是视图名），企业自己的库写成 SELECT … FROM 原来那张表。

老版本用的列（source、table_name、schema_*）一个不改，升级过程中老的 Pod 照常能用。
★ 回退：先删掉新版本建的数据集（老代码没有它们要的表名），图表会显示「数据集已删除」。
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "r0005"
down_revision: str | Sequence[str] | None = "r0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ORIGIN = """
UPDATE rp_dataset d SET origin = CASE
    WHEN d.source = 'promql' THEN 'metrics' ELSE 'view' END
FROM rp_connection c
WHERE c.conn_uuid = d.conn_uuid AND c.source = 'provided'
"""

VIEW_SQL = """
UPDATE rp_dataset d SET
    views = jsonb_build_array(d.table_name),
    query_text = 'SELECT ' || f.columns || E'\\nFROM ' || d.table_name
FROM (
    SELECT x.dataset_uuid, string_agg(x.code, ', ' ORDER BY x.position, x.id) AS columns
    FROM rp_dataset_field x JOIN rp_dataset y ON y.dataset_uuid = x.dataset_uuid
    WHERE x.code <> 'tenant_uuid' AND NOT jsonb_exists(y.schema_missing, x.code)
    GROUP BY x.dataset_uuid
) f
WHERE f.dataset_uuid = d.dataset_uuid AND d.source = 'table' AND d.origin = 'view'
"""

OWN_SQL = """
UPDATE rp_dataset d SET query_text = 'SELECT ' || f.columns || E'\\nFROM ' || f.from_table
FROM (
    SELECT y.dataset_uuid,
        string_agg(
            CASE WHEN c.kind = 'postgresql'
                THEN '"' || replace(x.code, '"', '""') || '"'
                ELSE '`' || replace(x.code, '`', '``') || '`' END,
            ', ' ORDER BY x.position, x.id
        ) AS columns,
        max(CASE WHEN c.kind = 'postgresql'
            THEN coalesce('"' || replace(c.schema_name, '"', '""') || '".', '')
                || '"' || replace(y.table_name, '"', '""') || '"'
            ELSE '`' || replace(y.table_name, '`', '``') || '`' END) AS from_table
    FROM rp_dataset y
    JOIN rp_connection c ON c.conn_uuid = y.conn_uuid
    JOIN rp_dataset_field x ON x.dataset_uuid = y.dataset_uuid
    WHERE y.source = 'table' AND y.origin = 'own' AND NOT jsonb_exists(y.schema_missing, x.code)
    GROUP BY y.dataset_uuid
) f
WHERE f.dataset_uuid = d.dataset_uuid
"""

MADE_LATER = (
    "SELECT dataset_uuid FROM rp_dataset"
    " WHERE conn_uuid IS NULL OR (table_name = '' AND source = 'table')"
)


def upgrade() -> None:
    op.add_column(
        "rp_dataset", sa.Column("origin", sa.String(16), nullable=False, server_default="own")
    )
    op.create_check_constraint(
        "ck_rp_dataset_origin_enum", "rp_dataset", "origin IN ('view','own','metrics')"
    )
    op.add_column("rp_dataset", sa.Column("query_text", sa.Text(), nullable=True))
    op.add_column("rp_dataset", sa.Column("views", JSONB(), nullable=False, server_default="[]"))
    op.alter_column("rp_dataset", "conn_uuid", existing_type=sa.Uuid(), nullable=True)
    op.add_column(
        "rp_dataset_metric", sa.Column("unit", sa.Text(), nullable=False, server_default="")
    )
    for statement in (ORIGIN, VIEW_SQL, OWN_SQL):
        op.execute(statement)


def downgrade() -> None:
    for table in ("rp_dataset_metric", "rp_dataset_field", "rp_dataset"):
        op.execute(f"DELETE FROM {table} WHERE dataset_uuid IN ({MADE_LATER})")
    op.drop_column("rp_dataset_metric", "unit")
    op.alter_column("rp_dataset", "conn_uuid", existing_type=sa.Uuid(), nullable=False)
    op.drop_column("rp_dataset", "views")
    op.drop_column("rp_dataset", "query_text")
    op.drop_constraint("ck_rp_dataset_origin_enum", "rp_dataset", type_="check")
    op.drop_column("rp_dataset", "origin")
