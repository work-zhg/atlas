from __future__ import annotations

import importlib

import mock_alembic
from atlas_monitoring.db.models import Base


def test_tables_match_the_models() -> None:
    first, *later = (
        importlib.import_module(f"atlas_monitoring.migrations.versions.{name}")
        for name in (
            "a0001_initial",
            "a0002_delivery_message",
            "a0003_people",
            "a0004_channel_bot",
            "a0005_system_alerts",
            "a0006_languages",
            "a0007_business_alerts",
            "a0008_views",
        )
    )
    built = mock_alembic.run(first).metadata
    for step in later:
        ran = mock_alembic.run(step)
        for name, args, options in ran.calls:
            if name == "add_column":
                built.tables[args[0]].append_column(args[1])
            if name == "alter_column":
                built.tables[args[0]].columns[args[1]].nullable = options["nullable"]
        for table in ran.metadata.tables.values():
            table.to_metadata(built)
    assert mock_alembic.differences(built, Base.metadata) == []
    dropped = {
        args[0]
        for step in (first, *later)
        for _, args, _ in mock_alembic.run(step, "downgrade").calls
    }
    assert dropped >= set(built.tables) - {"mon_messenger"}
