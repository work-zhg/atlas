from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Any
from uuid import UUID

import mock_alembic
from atlas_agent.db.models import Base
from sqlalchemy.ext.asyncio import AsyncSession

from tests.fake_uc import TEST_TENANT

_VERSIONS = Path(__file__).resolve().parents[1] / "src/atlas_agent/migrations/versions"
_REVISIONS = ("0001_initial", "0008_deepseek_models", "0035_sandbox_base")
_TABLES = ("model_catalog", "sandbox_template")

__all__ = ["plant"]


def _rows() -> list[tuple[str, dict[str, Any]]]:
    out = []
    for revision in _REVISIONS:
        spec = importlib.util.spec_from_file_location(revision, _VERSIONS / f"{revision}.py")
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        for name, args, _kw in mock_alembic.run(module).calls:
            if name == "bulk_insert" and args[0].name in _TABLES:
                out += [(args[0].name, row) for row in args[1]]
    return out


async def plant(session: AsyncSession) -> None:
    user = UUID("00000000-0000-0000-0000-000000000001")
    await session.execute(
        Base.metadata.tables["app_user"]
        .insert()
        .values(user_uuid=user, name="default", tenant_uuid=UUID(TEST_TENANT))
    )
    for name, row in _rows():
        table = Base.metadata.tables[name]
        values = {k: v for k, v in row.items() if k in table.columns}
        await session.execute(table.insert().values(**values))
    await session.commit()
