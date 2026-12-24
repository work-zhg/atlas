"""迁移建出来的表和模型声明的一样。"""

from __future__ import annotations

import importlib

import mock_alembic
from atlas_monitoring.db.models import Base


def test_tables_match_the_models() -> None:
    first = importlib.import_module("atlas_monitoring.migrations.versions.a0001_initial")
    built = mock_alembic.run(first).metadata
    assert mock_alembic.differences(built, Base.metadata) == []
    dropped = {args[0] for name, args, _ in mock_alembic.run(first, "downgrade").calls}
    assert dropped >= set(built.tables)
