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
    sa.Column("note_text", JSONType, nullable=True),
    sa.Column("operation_uuid", UUIDType, nullable=True),
    sa.Column("done_at", UTCDateTime(), nullable=False),
    sa.PrimaryKeyConstraint("id", name="pk_app_tenant_setup"),
    sa.UniqueConstraint("record_uuid", name="uk_app_tenant_setup_record"),
    sa.UniqueConstraint("tenant_uuid", "item", name="uk_app_tenant_setup_item"),
)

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
