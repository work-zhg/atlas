"""本库唯一的表：初始化记录 app_tenant_setup。

建在宿主自己的库里，表名带 app_ 前缀，以免和宿主的表重名。

    app_tenant_setup   一个租户的一个初始化项做过了（只记做了的）：做出了什么（ref）、
                       给运营人员看的一句话（note）、运营中心哪次操作做的

★ 它是租户数据，但不是宿主的 ORM 表：按 tenant_uuid 显式过滤，关闭租户时由 TenantLifecycle.delete
  在宿主的表删完之后删掉。
★ 迁移链：0001 建过两张表（app_tenant_state、app_ops_request），0002 删掉了（业务系统不存
  租户状态）；0003 建 app_tenant_setup。宿主照旧在自己的迁移步骤里调一次 atlas_opsapi.upgrade。
"""

from __future__ import annotations

import sqlalchemy as sa
from atlas_appconfig.db import UTCDateTime, UUIDType

__all__ = ["metadata", "setup_table"]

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
