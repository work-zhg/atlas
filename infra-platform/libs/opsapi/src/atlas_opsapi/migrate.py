"""建表：库自带 alembic 迁移，宿主的 ServiceSchema 带上它（和应用配置库一样）。

    SCHEMA = ServiceSchema(MIGRATIONS_DIR, embedded=(atlas_appconfig.SCHEMA, atlas_opsapi.SCHEMA))

★ 版本表是独立的 app_opsapi_alembic_version，和宿主自己的迁移互不影响。
"""

from __future__ import annotations

from pathlib import Path

from atlas_lifecycle import EmbeddedSchema

__all__ = ["SCHEMA", "downgrade", "upgrade"]

SCHEMA = EmbeddedSchema(Path(__file__).parent / "migrations", "app_opsapi_alembic_version")

upgrade = SCHEMA.upgrade
downgrade = SCHEMA.downgrade
