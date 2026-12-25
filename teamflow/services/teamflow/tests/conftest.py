from __future__ import annotations

import os
from collections.abc import AsyncIterator, Iterator

import pytest
from atlas_teamflow.db.session import get_engine, get_sessionmaker
from atlas_teamflow.settings import get_settings

TEST_DB = "atlas_teamflow_test"
TEST_URL = f"postgresql+asyncpg://unit-test.invalid/{TEST_DB}"


@pytest.fixture(scope="session", autouse=True)
def _test_database() -> Iterator[None]:
    saved = os.environ.get("ATLAS_TF_DATABASE_URL")
    os.environ["ATLAS_TF_DATABASE_URL"] = TEST_URL
    os.environ["ATLAS_TF_REDIS_URL"] = ""
    os.environ["ATLAS_TF_EMBEDDED_WORKER"] = "true"
    get_settings.cache_clear()

    get_engine.cache_clear()
    get_sessionmaker.cache_clear()
    try:
        yield
    finally:
        for k in ("ATLAS_TF_REDIS_URL", "ATLAS_TF_EMBEDDED_WORKER"):
            os.environ.pop(k, None)
        if saved is None:
            os.environ.pop("ATLAS_TF_DATABASE_URL", None)
        else:
            os.environ["ATLAS_TF_DATABASE_URL"] = saved
        get_settings.cache_clear()


@pytest.fixture(autouse=True)
async def _clean() -> AsyncIterator[None]:
    yield
    await get_engine().dispose()
