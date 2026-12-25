from __future__ import annotations

from pathlib import Path

import pytest
from gw_harness import Gateway


@pytest.fixture
def fresh(tmp_path: Path) -> Gateway:
    g = Gateway(tmp_path)
    g.prepare()
    return g


@pytest.fixture
def gw(fresh: Gateway) -> Gateway:
    fresh.publish(fresh.key)
    fresh.start()
    return fresh
