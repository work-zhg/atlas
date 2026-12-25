from __future__ import annotations

from collections.abc import AsyncIterator

import mock_pg
import pytest
from argon2 import PasswordHasher
from atlas_usercenter import security
from atlas_usercenter.db.session import get_engine, get_sessionmaker
from atlas_usercenter.kernel.audit import Actor
from atlas_usercenter.provisioning.service import TenantProvisioning
from atlas_usercenter.provisioning.spec import AdminSpec
from atlas_usercenter.settings import get_settings
from uc_testkit import OPS_KEY


def _forget() -> None:
    for cached in (get_settings, get_engine, get_sessionmaker):
        cached.cache_clear()


@pytest.fixture(autouse=True)
async def _clean(monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[None]:
    monkeypatch.setenv("ATLAS_UC_DATABASE_URL", mock_pg.URL)
    monkeypatch.setenv("ATLAS_UC_OPS_API_KEY", OPS_KEY)
    monkeypatch.setenv("ATLAS_UC_COOKIE_PATH_PREFIX", "")
    monkeypatch.setattr(
        security, "_hasher", PasswordHasher(time_cost=1, memory_cost=8, parallelism=1)
    )
    _forget()
    mock_pg.reset()
    async with get_sessionmaker()() as session:
        opened = await TenantProvisioning(session, Actor.system(), get_settings()).open_first(
            "星海科技", AdminSpec(account="admin", name="管理员", email="admin@xinghai.com")
        )
        await session.commit()
    assert opened.temp_password
    monkeypatch.setenv("UC_TEST_ADMIN_TEMP", opened.temp_password)
    yield
    await get_engine().dispose()
    _forget()
