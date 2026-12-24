"""监控告警平台测试夹具。

★ 单元测试，什么外部服务都不连：库是内存里的替身（infra-platform/testing/mock_pg.py），
  分析库、Prometheus、Alertmanager、规则文件、发消息都是进程内的替身（fakes.py），KMS 是 LocalKms。
★ 生成的 PromQL 对不对只能看文字；Prometheus 认不认，由发布时的 promtool 检查，这里证明不了。
"""

from __future__ import annotations

import os
from collections.abc import AsyncIterator
from typing import Any

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

DB_URL = "postgresql+asyncpg://unit-test.invalid/atlas_monitoring_test"
OPS_KEY = "ops-test-key"
ALERT_TOKEN = "alert-test-token"

os.environ["ATLAS_MONITORING_DATABASE_URL"] = DB_URL
os.environ["ATLAS_MONITORING_OPS_API_KEY"] = OPS_KEY
os.environ["ATLAS_MONITORING_ALERT_TOKEN"] = ALERT_TOKEN


@pytest.fixture
async def world() -> AsyncIterator[Any]:
    """装好的监控告警平台。"""
    from fakes import World

    engine = create_async_engine(DB_URL)
    w = await World.build(async_sessionmaker(engine, expire_on_commit=False))
    yield w
    await w.m.aclose()
    await engine.dispose()
