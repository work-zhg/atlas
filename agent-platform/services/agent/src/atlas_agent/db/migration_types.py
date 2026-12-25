from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from atlas_servicekit import UTCDateTime
from sqlalchemy.dialects import postgresql

UUID_COL = sa.Uuid(as_uuid=True)

JSON_COL = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")
JSON_COL_NULLABLE = sa.JSON(none_as_null=True).with_variant(
    postgresql.JSONB(none_as_null=True), "postgresql"
)

TS_COL = UTCDateTime


def dialect() -> str:
    return op.get_bind().dialect.name


def now_default() -> sa.TextClause:
    return (
        sa.text("CURRENT_TIMESTAMP(6)") if dialect() in ("mysql", "mariadb") else sa.text("now()")
    )


def uuid_pk_default() -> sa.TextClause | None:
    return None if dialect() in ("mysql", "mariadb") else sa.text("gen_random_uuid()")


def text_default(value: str) -> str | None:
    return None if dialect() in ("mysql", "mariadb") else value
