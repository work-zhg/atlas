"""建表：库自带 alembic 迁移，宿主的 ServiceSchema 带上它（atlas_lifecycle），和自己的一起迁移。

    SCHEMA = ServiceSchema(MIGRATIONS_DIR, embedded=(atlas_appconfig.SCHEMA,))

★ 版本表是独立的 app_config_alembic_version：库升级表结构时宿主再跑一次即可，和宿主自己的
  迁移互不影响。
"""

from __future__ import annotations

from pathlib import Path

from atlas_lifecycle import EmbeddedSchema

__all__ = ["SCHEMA", "downgrade", "upgrade"]

SCHEMA = EmbeddedSchema(Path(__file__).parent / "migrations", "app_config_alembic_version")

upgrade = SCHEMA.upgrade
downgrade = SCHEMA.downgrade
