"""本库自己的两张表。

建在宿主自己的库里，表名带 app_ 前缀，以免和宿主的表重名。

    app_tenant_setup   一个租户的一个初始化项做过了（只记做了的）：做出了什么（ref）、
                       给运营人员看的一句话（note）、运营中心哪次操作做的
    app_job_report     一个实例的定时任务现在跑得怎么样（job_board.py），每个实例一行

★ app_tenant_setup 是租户数据，但不是宿主的 ORM 表：按 tenant_uuid 显式过滤，关闭租户时由
  TenantLifecycle.delete 在宿主的表删完之后删掉。
★ 迁移链：0001 建过两张表（app_tenant_state、app_ops_request），0002 删掉了（业务系统不存
  租户状态）；0003 建 app_tenant_setup，0004 建 app_job_report。宿主照旧在自己的
  迁移步骤里调一次 atlas_opsapi.upgrade。
"""

from __future__ import annotations

import sqlalchemy as sa
from atlas_appconfig.db import JSONType, UTCDateTime, UUIDType

__all__ = ["job_report_table", "metadata", "setup_table"]

metadata = sa.MetaData()

_ID = sa.BigInteger().with_variant(sa.Integer(), "sqlite")

setup_table = sa.Table(
    "app_tenant_setup",
    metadata,
    sa.Column("id", _ID, primary_key=True, autoincrement=True),
    sa.Column("record_uuid", UUIDType, nullable=False),
    sa.Column("tenant_uuid", UUIDType, nullable=False),
    sa.Column("item", sa.String(64), nullable=False),
    sa.Column("ref", sa.String(200), nullable=True),
    sa.Column("note", sa.String(500), nullable=False, server_default=""),
    sa.Column("operation_uuid", UUIDType, nullable=True),
    sa.Column("done_at", UTCDateTime(), nullable=False),
    sa.PrimaryKeyConstraint("id", name="pk_app_tenant_setup"),
    sa.UniqueConstraint("record_uuid", name="uk_app_tenant_setup_record"),
    sa.UniqueConstraint("tenant_uuid", "item", name="uk_app_tenant_setup_item"),
)

#: ★ 和租户无关：一个实例跑全部企业的任务
job_report_table = sa.Table(
    "app_job_report",
    metadata,
    sa.Column("id", _ID, primary_key=True, autoincrement=True),
    sa.Column("instance", sa.String(255), nullable=False),
    sa.Column("jobs", JSONType, nullable=False),
    sa.Column("reported_at", UTCDateTime(), nullable=False),
    sa.PrimaryKeyConstraint("id", name="pk_app_job_report"),
    sa.UniqueConstraint("instance", name="uk_app_job_report_instance"),
)
