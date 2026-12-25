"""迁移建出来的表和模型声明的一样。"""

from __future__ import annotations

import importlib

import mock_alembic
from atlas_monitoring.db.models import Base


def test_tables_match_the_models() -> None:
    first, second = (
        importlib.import_module(f"atlas_monitoring.migrations.versions.{name}")
        for name in ("a0001_initial", "a0002_delivery_message")
    )
    built = mock_alembic.run(first).metadata
    for name, (table, column), _ in mock_alembic.run(second).calls:
        assert name == "add_column"
        built.tables[table].append_column(column)
    assert mock_alembic.differences(built, Base.metadata) == []
    dropped = {args[0] for name, args, _ in mock_alembic.run(first, "downgrade").calls}
    assert dropped >= set(built.tables)
