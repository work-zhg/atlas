"""用户中心测试夹具。

★ 不连数据库：mock_pg 顶替 asyncpg 这一层，表放在内存里。业务代码、ORM、租户过滤都照常走。
★ 每个用例前清空全部表、同步内置应用、建好第一个企业和它的超级管理员。
"""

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
    # 运营接口的签名密钥（uc_testkit.OpsClient 用同一把）
    monkeypatch.setenv("ATLAS_UC_OPS_API_KEY", OPS_KEY)
    # 测试客户端直接访问 /api/…（没有网关的 /uc 前缀）：刷新令牌的 Cookie 路径也不带前缀
    monkeypatch.setenv("ATLAS_UC_COOKIE_PATH_PREFIX", "")
    # 密码哈希故意做得慢；用例里只要算法对，不要慢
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
