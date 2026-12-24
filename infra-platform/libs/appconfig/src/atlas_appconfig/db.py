"""两张表（建在宿主自己的库里，表名带 app_config 前缀，以免和宿主的表重名）和跨方言的列类型。

    app_config            一个 key 一行系统值，再加改过它的每个租户各一行：类型（value_kind、
                          element_kind）、作用域、当前值、版本
    app_config_revision   每个版本一行，只追加；(config_uuid, version) 唯一，是 CAS 之外的第二道防线
                          （每一行配置 —— 系统值或某个租户的值 —— 有自己的 config_uuid）

★ 系统值的 tenant_uuid 存成全零 UUID（SYSTEM_ROW），不存 NULL：唯一约束 (key, tenant_uuid) 在
  PG 和 MySQL 上都要把系统值当成一个值，NULL 做不到（PG 的 NULLS NOT DISTINCT MySQL 没有）。
  这个约定只在仓储读写时出现，代码里一律用 ConfigItem.tenant_uuid is None 表示系统值。

★ 列类型在这里定义，服务底座（atlas_servicekit.db）直接用：PG 上 JSONB、UUID 原生，MySQL 上 JSON、
  CHAR(32)；时间进出都是 aware 的 UTC。
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, cast
from uuid import UUID

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
from sqlalchemy.engine import Dialect
from sqlalchemy.types import TypeDecorator

__all__ = [
    "SYSTEM_ROW",
    "JSONType",
    "UTCDateTime",
    "UUIDType",
    "affected",
    "config_table",
    "metadata",
    "revision_table",
]


def affected(result: sa.Result[Any]) -> int:
    """一条 UPDATE / DELETE / INSERT 实际改了几行。"""
    return cast(sa.CursorResult[Any], result).rowcount


UUIDType = sa.Uuid(as_uuid=True)
JSONType = sa.JSON(none_as_null=True).with_variant(
    postgresql.JSONB(none_as_null=True), "postgresql"
)


class UTCDateTime(TypeDecorator[datetime]):
    """进出这一层的 datetime 一律是 aware 的 UTC；MySQL 上是 DATETIME(6)。"""

    impl = sa.DateTime(timezone=True)
    cache_ok = True

    def load_dialect_impl(self, dialect: Dialect) -> Any:
        if dialect.name in ("mysql", "mariadb"):
            from sqlalchemy.dialects import mysql

            return dialect.type_descriptor(mysql.DATETIME(fsp=6))
        return dialect.type_descriptor(self.impl)

    def process_bind_param(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            raise ValueError("只接受带时区的时间")
        value = value.astimezone(UTC)
        return value.replace(tzinfo=None) if dialect.name in ("mysql", "mariadb") else value

    def process_result_value(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        if value is None:
            return None
        return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


#: 系统值那一行的 tenant_uuid（见模块说明）
SYSTEM_ROW = UUID(int=0)

metadata = sa.MetaData()

config_table = sa.Table(
    "app_config",
    metadata,
    sa.Column(
        "id",
        sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
        primary_key=True,
        autoincrement=True,
    ),
    sa.Column("config_uuid", UUIDType, nullable=False),
    sa.Column("key", sa.String(128), nullable=False),
    sa.Column("scope", sa.String(16), nullable=False),
    sa.Column("tenant_uuid", UUIDType, nullable=False),
    sa.Column("value_kind", sa.String(16), nullable=False),
    sa.Column("element_kind", sa.String(16), nullable=True),
    sa.Column("value", JSONType, nullable=True),
    sa.Column("version", sa.Integer(), nullable=False),
    sa.Column("description", sa.Text(), nullable=False),
    sa.Column("updated_by", sa.String(64), nullable=False),
    sa.Column("created_at", UTCDateTime(), nullable=False),
    sa.Column("updated_at", UTCDateTime(), nullable=False),
    sa.UniqueConstraint("config_uuid", name="uk_app_config_uuid"),
    sa.UniqueConstraint("key", "tenant_uuid", name="uk_app_config_key_tenant"),
)

revision_table = sa.Table(
    "app_config_revision",
    metadata,
    sa.Column(
        "id",
        sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
        primary_key=True,
        autoincrement=True,
    ),
    sa.Column("revision_uuid", UUIDType, nullable=False),
    sa.Column("config_uuid", UUIDType, nullable=False),
    sa.Column("version", sa.Integer(), nullable=False),
    sa.Column("value", JSONType, nullable=True),
    sa.Column("note", sa.Text(), nullable=False),
    sa.Column("changed_by", sa.String(64), nullable=False),
    sa.Column("created_at", UTCDateTime(), nullable=False),
    sa.UniqueConstraint("revision_uuid", name="uk_app_config_revision_uuid"),
    sa.UniqueConstraint("config_uuid", "version", name="uk_app_config_revision_version"),
)
