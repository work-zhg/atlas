"""网关测试共用的夹具：一台公钥已就绪的网关（在测试进程里，不起 OpenResty）。"""

from __future__ import annotations

from pathlib import Path

import pytest
from gw_harness import Gateway


@pytest.fixture
def fresh(tmp_path: Path) -> Gateway:
    """配置渲染好了、还没启动的网关。"""
    g = Gateway(tmp_path)
    g.prepare()
    return g


@pytest.fixture
def gw(fresh: Gateway) -> Gateway:
    """公钥已就绪的网关（kid = k-1）。"""
    fresh.publish(fresh.key)
    fresh.start()
    return fresh
