from __future__ import annotations

from pathlib import Path

from atlas_lifecycle import EmbeddedSchema

__all__ = ["SCHEMA", "downgrade", "upgrade"]

SCHEMA = EmbeddedSchema(Path(__file__).parent / "migrations", "app_opsapi_alembic_version")

upgrade = SCHEMA.upgrade
downgrade = SCHEMA.downgrade
