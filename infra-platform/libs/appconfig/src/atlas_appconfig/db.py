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
    return cast(sa.CursorResult[Any], result).rowcount


UUIDType = sa.Uuid(as_uuid=True)
JSONType = sa.JSON(none_as_null=True).with_variant(
    postgresql.JSONB(none_as_null=True), "postgresql"
)


class UTCDateTime(TypeDecorator[datetime]):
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
