"""数据平台测试夹具。

★ 单元测试，什么外部服务都不连：元数据库是内存里的替身（infra-platform/testing/mock_pg.py，每个用例
  前清空），业务库是 business.Business，分析库是 fakes.FakeWarehouse，K8s、报表平台也是进程内的
  替身（fakes.py），KMS 是客户端库的 LocalKms。
★ 发给 StarRocks、业务库的语句对不对，看语句本身（test_warehouse.py、test_seatunnel.py）；它们在真库
  上能不能执行、权限拦不拦得住，这里证明不了。
"""

from __future__ import annotations

import os
from collections.abc import AsyncIterator
from typing import Any

import mock_pg
import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

META_URL = "postgresql+asyncpg://unit-test.invalid/atlas_dataplatform_test"
OPS_KEY = "ops-test-key"
READER_KEY = "reader-test-key"

os.environ["ATLAS_DATAPLATFORM_DATABASE_URL"] = META_URL
os.environ["ATLAS_DATAPLATFORM_OPS_API_KEY"] = OPS_KEY
os.environ["ATLAS_DATAPLATFORM_READER_KEY"] = READER_KEY


def _downstream(params: dict[str, Any]) -> tuple[list[str], list[tuple[Any, ...]]]:
    """RunQueue._downstream 的递归查询：一个运行的全部下游。"""
    links = mock_pg.rows("dp_run_upstream")
    found: list[Any] = []
    todo = [params["r"]]
    while todo:
        up = todo.pop()
        new = [r["run_uuid"] for r in links if r["upstream_run_uuid"] == up]
        new = [u for u in new if u not in found]
        found += new
        todo += new
    return ["run_uuid"], [(u,) for u in found]


@pytest.fixture
async def sessions() -> AsyncIterator[object]:
    """空的元数据库。"""
    mock_pg.on_sql("WITH RECURSIVE d(run_uuid)", _downstream)
    engine = create_async_engine(META_URL)
    yield async_sessionmaker(engine, expire_on_commit=False)
    await engine.dispose()


@pytest.fixture
def business(monkeypatch: pytest.MonkeyPatch) -> Any:
    """空的业务库，六张导出视图都开好了。"""
    from atlas_dataplatform.catalog import reader
    from business import Business

    b = Business()
    monkeypatch.setattr(reader.asyncpg, "connect", b.connect)
    return b


@pytest.fixture
async def world(sessions: Any, business: Any) -> AsyncIterator[Any]:
    """装好的数据平台。"""
    from world import World

    w = await World.build(sessions, business)
    yield w
    await w.aclose()
