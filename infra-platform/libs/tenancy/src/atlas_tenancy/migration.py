from __future__ import annotations

from collections.abc import Sequence
from typing import Any
from uuid import UUID

import sqlalchemy as sa

__all__ = ["add_tenant", "drop_tenant", "scope_unique", "unscope_unique"]

COLUMN = "tenant_uuid"


def add_tenant(op: Any, table: str, *, backfill: UUID, index: bool = True) -> None:
    op.add_column(table, sa.Column(COLUMN, sa.Uuid(), nullable=True))
    t = sa.table(table, sa.column(COLUMN, sa.Uuid()))
    op.execute(t.update().values({COLUMN: backfill}))
    op.alter_column(table, COLUMN, existing_type=sa.Uuid(), nullable=False)
    if index:
        op.create_index(f"ix_{table}_{COLUMN}", table, [COLUMN])


def drop_tenant(op: Any, table: str, *, index: bool = True) -> None:
    if index:
        op.drop_index(f"ix_{table}_{COLUMN}", table_name=table)
    op.drop_column(table, COLUMN)


def scope_unique(
    op: Any, table: str, old: str | None, columns: Sequence[str], *, name: str | None = None
) -> str:
    if old:
        op.drop_constraint(old, table, type_="unique")
    new = name or f"uq_{table}_{COLUMN}_{'_'.join(columns)}"
    op.create_unique_constraint(new, table, [COLUMN, *columns])
    return new


def unscope_unique(op: Any, table: str, new: str, old: str, columns: Sequence[str]) -> None:
    op.drop_constraint(new, table, type_="unique")
    op.create_unique_constraint(old, table, list(columns))
